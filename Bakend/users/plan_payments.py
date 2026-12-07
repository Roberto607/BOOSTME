import logging
import importlib
import re
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from .models import PlanPaymentInvoice, Transaction, User, UserPlan


logger = logging.getLogger(__name__)
TRANSFER_TOPIC = '0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'
MAX_LOG_BLOCK_RANGE = 2000
BSC_CHAIN_ID = 56


class PlanPaymentError(Exception):
    pass


class PaymentConfigurationError(PlanPaymentError):
    pass


class InvalidPaymentTransaction(PlanPaymentError):
    pass


def _web3_module():
    try:
        return importlib.import_module('web3')
    except ImportError as error:
        raise PaymentConfigurationError(
            'La verificación de pagos requiere la dependencia web3.'
        ) from error


def _as_hex(value):
    if isinstance(value, str):
        return value if value.startswith('0x') else f'0x{value}'
    return '0x' + bytes(value).hex()


def get_bsc_payment_client():
    if not settings.BSC_RPC_URL:
        raise PaymentConfigurationError('La verificación de pagos BSC no está configurada.')
    if not 0 <= settings.BSC_USDT_DECIMALS <= 36:
        raise PaymentConfigurationError('La configuración de decimales USDT en BSC no es válida.')
    if settings.PLAN_PAYMENT_CONFIRMATIONS < 1:
        raise PaymentConfigurationError('La cantidad de confirmaciones de pago debe ser positiva.')
    web3_module = _web3_module()
    web3_class = web3_module.Web3
    if not web3_class.is_address(settings.BSC_USDT_CONTRACT_ADDRESS):
        raise PaymentConfigurationError('La dirección del contrato USDT en BSC no es válida.')
    if not web3_class.is_address(settings.PLAN_PAYMENT_ADDRESS):
        raise PaymentConfigurationError('La dirección receptora de pagos no es válida.')

    try:
        web3 = web3_class(web3_class.HTTPProvider(
            settings.BSC_RPC_URL,
            request_kwargs={'timeout': 10},
        ))
        if not web3.is_connected():
            raise PaymentConfigurationError('No se pudo conectar con la red BSC.')
        if web3.eth.chain_id != BSC_CHAIN_ID:
            raise PaymentConfigurationError('El proveedor RPC configurado no corresponde a BSC.')
        return (
            web3,
            web3_class.to_checksum_address(settings.BSC_USDT_CONTRACT_ADDRESS),
            web3_class.to_checksum_address(settings.PLAN_PAYMENT_ADDRESS),
        )
    except PaymentConfigurationError:
        raise
    except Exception as error:
        logger.warning('BSC payment RPC unavailable (%s).', type(error).__name__)
        raise PaymentConfigurationError('No se pudo consultar la red BSC.') from error


def normalize_wallet_address(value):
    web3_class = _web3_module().Web3
    if not isinstance(value, str) or not web3_class.is_address(value):
        raise ValueError('La dirección de wallet no es válida.')
    return web3_class.to_checksum_address(value)


def _address_topic(address):
    return '0x' + address.lower()[2:].rjust(64, '0')


def _payer_from_log(log):
    topics = log.get('topics') or []
    if len(topics) < 2:
        return ''
    topic = _as_hex(topics[1])
    if not re.fullmatch(r'0x[0-9a-fA-F]{64}', topic):
        return ''
    address = '0x' + topic[-40:]
    return '' if address.lower() == '0x' + ('0' * 40) else address


def _log_matches_invoice(log, invoice, token_address):
    topics = log.get('topics') or []
    if (
        len(topics) < 3
        or log.get('address', '').lower() != token_address.lower()
        or (
            invoice.payer_address
            and _as_hex(topics[1]).lower() != _address_topic(invoice.payer_address).lower()
        )
        or _as_hex(topics[2]).lower() != _address_topic(invoice.recipient_address).lower()
        or not _payer_from_log(log)
    ):
        return False

    try:
        transferred_units = int(_as_hex(log['data']), 16)
    except (KeyError, TypeError, ValueError):
        return False

    expected_units = int(
        Decimal(invoice.usdt_amount) * (Decimal(10) ** settings.BSC_USDT_DECIMALS)
    )
    return transferred_units == expected_units


def _activate_paid_plan(invoice, transaction_hash, payer_address=None):
    try:
        with transaction.atomic():
            locked_invoice = PlanPaymentInvoice.objects.select_for_update().get(pk=invoice.pk)
            if locked_invoice.status == 'confirmed':
                return locked_invoice

            if PlanPaymentInvoice.objects.filter(tx_hash=transaction_hash).exclude(
                pk=locked_invoice.pk
            ).exists() or Transaction.objects.filter(
                transaction_type='deposit',
                tx_hash=transaction_hash,
            ).exists():
                raise InvalidPaymentTransaction('Esta transacción ya fue utilizada.')

            if payer_address:
                locked_invoice.payer_address = payer_address
            locked_invoice.status = 'confirmed'
            locked_invoice.tx_hash = transaction_hash
            locked_invoice.confirmed_at = timezone.now()
            locked_invoice.save(
                update_fields=['payer_address', 'status', 'tx_hash', 'confirmed_at']
            )

            user = User.objects.select_for_update().get(pk=locked_invoice.user_id)
            user_plan, _ = UserPlan.objects.select_for_update().get_or_create(
                user=user,
                defaults={'plan_name': 'Free', 'is_active': False},
            )
            user_plan.plan_name = locked_invoice.plan_name
            user_plan.is_active = True
            user_plan.activate_plan()

            user.refresh_from_db()
            user.has_financial_activation = True
            user.is_active = True
            user.save(update_fields=['has_financial_activation', 'is_active'])

            Transaction.objects.create(
                user=user,
                transaction_type='deposit',
                status='completed',
                usdt_amount=locked_invoice.usdt_amount,
                user_wallet_address=locked_invoice.payer_address,
                blockchain_network='bsc',
                tx_hash=transaction_hash,
                tx_status='confirmed',
                description=f'Pago verificado del plan {locked_invoice.plan_name} en BSC.',
            )
            return locked_invoice
    except IntegrityError as error:
        if PlanPaymentInvoice.objects.filter(tx_hash=transaction_hash).exclude(
            pk=invoice.pk
        ).exists() or Transaction.objects.filter(
            transaction_type='deposit',
            tx_hash=transaction_hash,
        ).exists():
            raise InvalidPaymentTransaction('Esta transacción ya fue utilizada.') from error
        raise


def _check_submitted_transaction(invoice, web3, token_address, latest_block):
    transaction_hash = invoice.submitted_tx_hash
    try:
        receipt = web3.eth.get_transaction_receipt(transaction_hash)
    except Exception as error:
        not_found_error = importlib.import_module('web3.exceptions').TransactionNotFound
        if isinstance(error, not_found_error):
            return invoice
        logger.warning('Could not read BSC payment receipt (%s).', type(error).__name__)
        raise PaymentConfigurationError('No se pudo consultar la transacción en BSC.') from error

    if receipt.status != 1:
        raise InvalidPaymentTransaction('La transacción en BSC no se completó correctamente.')

    transfer_log = next(
        (
            log for log in receipt.logs
            if _log_matches_invoice(log, invoice, token_address)
        ),
        None,
    )
    if transfer_log is None:
        raise InvalidPaymentTransaction(
            'La transacción no coincide con el token, monto y destino de depósito esperados.'
        )

    confirmations = latest_block - receipt.blockNumber + 1
    if confirmations < settings.PLAN_PAYMENT_CONFIRMATIONS:
        return invoice

    return _activate_paid_plan(
        invoice,
        transaction_hash,
        payer_address=_payer_from_log(transfer_log),
    )


def check_plan_payment(invoice):
    if invoice.status == 'confirmed':
        return invoice
    if not invoice.payer_address and not invoice.submitted_tx_hash:
        return invoice

    web3, token_address, _ = get_bsc_payment_client()
    try:
        latest_block = web3.eth.block_number
    except Exception as error:
        logger.warning('Could not read BSC block height (%s).', type(error).__name__)
        raise PaymentConfigurationError('No se pudo consultar el estado actual de BSC.') from error

    if invoice.submitted_tx_hash:
        return _check_submitted_transaction(
            invoice,
            web3,
            token_address,
            latest_block,
        )

    confirmation_blocks = max(1, settings.PLAN_PAYMENT_CONFIRMATIONS)
    last_confirmed_block = latest_block - confirmation_blocks + 1
    first_block = invoice.last_scanned_block + 1
    if first_block > last_confirmed_block:
        return invoice

    last_block = min(
        last_confirmed_block,
        first_block + MAX_LOG_BLOCK_RANGE - 1,
    )
    try:
        logs = web3.eth.get_logs({
            'address': token_address,
            'fromBlock': first_block,
            'toBlock': last_block,
            'topics': [
                TRANSFER_TOPIC,
                _address_topic(invoice.payer_address),
                _address_topic(invoice.recipient_address),
            ],
        })
    except Exception as error:
        logger.warning('Could not scan BSC payment logs (%s).', type(error).__name__)
        raise PaymentConfigurationError('No se pudieron consultar los depósitos en BSC.') from error

    for log in logs:
        if not _log_matches_invoice(log, invoice, token_address):
            continue

        transaction_hash = _as_hex(log['transactionHash']).lower()
        try:
            return _activate_paid_plan(invoice, transaction_hash)
        except InvalidPaymentTransaction:
            continue

    invoice.last_scanned_block = last_block
    invoice.save(update_fields=['last_scanned_block'])
    return invoice


def submit_plan_payment_transaction(invoice, transaction_hash):
    if not isinstance(transaction_hash, str) or not re.fullmatch(
        r'0x[a-fA-F0-9]{64}',
        transaction_hash,
    ):
        raise ValueError('El hash de transacción no es válido.')

    transaction_hash = transaction_hash.lower()
    if not invoice.payer_address and not invoice.payment_screenshot:
        raise InvalidPaymentTransaction(
            'Adjunta la captura del comprobante antes de verificar el pago.'
        )
    if PlanPaymentInvoice.objects.filter(tx_hash=transaction_hash).exclude(
        pk=invoice.pk
    ).exists() or Transaction.objects.filter(
        transaction_type='deposit',
        tx_hash=transaction_hash,
    ).exists():
        raise InvalidPaymentTransaction('Esta transacción ya fue utilizada.')

    if invoice.status == 'confirmed':
        return invoice

    invoice.submitted_tx_hash = transaction_hash
    invoice.save(update_fields=['submitted_tx_hash'])
    return check_plan_payment(invoice)
