from rest_framework import viewsets, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import PixabayImageCache, PixabayVideoCache, Task, TaskCompletion
from .serializers import TaskSerializer, TaskCompletionSerializer
from users.models import UserPlan, WEEKLY_WITHDRAWAL_LIMIT
from plan.models import PlanDefinition
import random
import logging
import math
import re
from django.utils import timezone
from django.db import transaction
from django.conf import settings
import os
import json
from urllib import parse
from urllib import error as urllib_error
import urllib.request as urllib_request
from referrals.models import ReferralSystem

logger = logging.getLogger(__name__)
VIDEO_REQUIRED_SECONDS = 20
VIDEO_WATCH_RATIO = 0.20
VIDEO_WATCH_MIN_SECONDS = 5
VIDEO_WATCH_MAX_SECONDS = 30
REFERRAL_GOAL_COUNT = 10
REFERRAL_GOAL_MARKER = 'invite_10'
PIXABAY_VIDEO_SEARCH_TERMS = ('nature', 'animals', 'travel', 'education', 'technology')
PIXABAY_IMAGE_SEARCH_TERMS = ('nature', 'animals', 'travel', 'food', 'art')


def get_required_video_watch_seconds(video_duration):
    try:
        duration = float(video_duration)
    except (TypeError, ValueError):
        return VIDEO_REQUIRED_SECONDS

    if not math.isfinite(duration) or duration <= 0:
        return VIDEO_REQUIRED_SECONDS

    return min(
        VIDEO_WATCH_MAX_SECONDS,
        max(VIDEO_WATCH_MIN_SECONDS, math.ceil(duration * VIDEO_WATCH_RATIO)),
    )


def get_video_task_required_seconds(content_data):
    content_data = content_data if isinstance(content_data, dict) else {}
    original_duration = content_data.get('original_duration')
    if original_duration is not None:
        return get_required_video_watch_seconds(original_duration)

    try:
        required_seconds = int(content_data.get('duration'))
    except (TypeError, ValueError):
        return VIDEO_REQUIRED_SECONDS

    if required_seconds <= 0:
        return VIDEO_REQUIRED_SECONDS
    return min(VIDEO_WATCH_MAX_SECONDS, max(VIDEO_WATCH_MIN_SECONDS, required_seconds))


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    permission_classes = [IsAuthenticated]
    queryset = Task.objects.all()

    def get_queryset(self):
        return Task.objects.filter(user=self.request.user, status='pending')

    def get_user_referral_count(self, user):
        return ReferralSystem.objects.filter(referred_by=user).count()

    @transaction.atomic
    def sync_referral_goal_task(self, user):
        completed_goal = Task.objects.filter(
            user=user,
            task_type='referral',
            status='completed',
            content_data__referral_goal=REFERRAL_GOAL_MARKER,
        ).exists()
        pending_referral_tasks = Task.objects.select_for_update().filter(
            user=user,
            task_type='referral',
            status='pending',
        )
        if completed_goal:
            pending_referral_tasks.delete()
            return None

        task = pending_referral_tasks.filter(
            content_data__referral_goal=REFERRAL_GOAL_MARKER,
        ).first() or pending_referral_tasks.order_by('-created_at').first()
        if not task:
            return None

        pending_referral_tasks.exclude(pk=task.pk).delete()
        referral_count = self.get_user_referral_count(user)
        content_data = task.content_data if isinstance(task.content_data, dict) else {}
        content_data = {
            **content_data,
            'title': f'Invita a {REFERRAL_GOAL_COUNT} referidos',
            'referral_goal': REFERRAL_GOAL_MARKER,
            'required_referrals': REFERRAL_GOAL_COUNT,
            'current_referrals': referral_count,
        }
        task.description = (
            f'Invita a {REFERRAL_GOAL_COUNT} personas usando tu enlace de referidos.'
        )
        task.content_data = content_data
        task.expires_at = None
        task.save(update_fields=['description', 'content_data', 'expires_at'])

        if referral_count >= REFERRAL_GOAL_COUNT:
            task.complete_task()
            return None

        return task

    def get_referral_goal_task_for_plan(self, user, configured_types):
        existing_task = self.sync_referral_goal_task(user)
        if existing_task:
            return existing_task

        already_completed = Task.objects.filter(
            user=user,
            task_type='referral',
            status='completed',
            content_data__referral_goal=REFERRAL_GOAL_MARKER,
        ).exists()
        referral_count = self.get_user_referral_count(user)
        if (
            'referral' not in configured_types
            or already_completed
            or referral_count >= REFERRAL_GOAL_COUNT
        ):
            return None

        return {
            'task_type': 'referral',
            'description': (
                f'Invita a {REFERRAL_GOAL_COUNT} personas usando tu enlace de referidos.'
            ),
            'boost_reward': 8.00,
            'content_type': 'text',
            'content_data': {
                'title': f'Invita a {REFERRAL_GOAL_COUNT} referidos',
                'referral_goal': REFERRAL_GOAL_MARKER,
                'required_referrals': REFERRAL_GOAL_COUNT,
                'current_referrals': referral_count,
            },
            'action_type': 'referral',
            'persistent': True,
        }

    def save_survey_preferences(self, user, survey_responses):
        preferred_task_types = []
        response_values = [
            str(value).strip().lower()
            for value in survey_responses.values()
            if value
        ]
        for value in response_values:
            if 'video' in value:
                preferred_task_types.append('video')
            if 'recompensa' in value or 'reward' in value:
                preferred_task_types.append('reward')
            if 'referid' in value:
                preferred_task_types.append('referral')
            if 'objetivo' in value or 'meta' in value or 'progreso' in value:
                preferred_task_types.append('goal')
            if 'encuesta' in value or 'preferencia' in value or 'feedback' in value:
                preferred_task_types.append('survey')
        if preferred_task_types:
            user.task_preferences = {
                'preferred_task_types': list(dict.fromkeys(preferred_task_types))
            }
            user.save(update_fields=['task_preferences'])

    def get_adgate_tasks(self, plan_name):
        """Obtener tareas de AdGate según el plan del usuario."""
        plan_tasks = {
            'Free': {
                'daily_limit': 10,
                'categories': ['videos', 'social', 'surveys'],
                'reward_range': [0.10, 1.00]
            },
            'Starter': {
                'daily_limit': 15,
                'categories': ['videos', 'social', 'surveys', 'app_installs'],
                'reward_range': [0.10, 2.00]
            },
            'Pro': {
                'daily_limit': 20,
                'categories': ['videos', 'social', 'surveys', 'app_installs', 'sign_up'],
                'reward_range': [0.10, 5.00]
            },
            'Elite': {
                'daily_limit': -1,  # ilimitadas
                'categories': ['all'],
                'reward_range': [0.10, 20.00]
            }
        }

        current_plan = plan_tasks.get(plan_name, plan_tasks['Free'])
        
        # Contenido de ejemplo para cada tipo de tarea
        adgate_offers = {
            'videos': [
                {
                    'id': 1,
                    'type': 'video',
                    'category': 'videos',
                    'title': 'Ver video publicitario',
                    'description': 'Ver video de 30 segundos',
                    'reward': random.uniform(*current_plan['reward_range']),
                    'url': 'https://adgatemedia.com/videos/123',
                    'platform': 'AdGate Media'
                }
            ],
            'social': [
                {
                    'id': 2,
                    'type': 'social',
                    'category': 'social',
                    'title': 'Seguir en Instagram',
                    'description': 'Seguir cuenta de Instagram',
                    'reward': random.uniform(*current_plan['reward_range']),
                    'url': 'https://adgatemedia.com/social/456',
                    'platform': 'AdGate Media'
                }
            ],
            'surveys': [
                {
                    'id': 3,
                    'type': 'survey',
                    'category': 'surveys',
                    'title': 'Encuesta de opinión',
                    'description': 'Completar encuesta de 5 minutos',
                    'reward': random.uniform(*current_plan['reward_range']),
                    'url': 'https://adgatemedia.com/surveys/789',
                    'platform': 'AdGate Media'
                }
            ],
            'app_installs': [
                {
                    'id': 4,
                    'type': 'app_install',
                    'category': 'app_installs',
                    'title': 'Instalar juego',
                    'description': 'Instalar y jugar 5 minutos',
                    'reward': random.uniform(*current_plan['reward_range']),
                    'url': 'https://adgatemedia.com/apps/101',
                    'platform': 'AdGate Media'
                }
            ],
            'sign_up': [
                {
                    'id': 5,
                    'type': 'sign_up',
                    'category': 'sign_up',
                    'title': 'Registro gratuito',
                    'description': 'Crear cuenta en servicio',
                    'reward': random.uniform(*current_plan['reward_range']),
                    'url': 'https://adgatemedia.com/signup/202',
                    'platform': 'AdGate Media'
                }
            ]
        }

        # Filtrar según el plan del usuario
        available_offers = []
        for category in current_plan['categories']:
            if category == 'all':
                available_offers.extend([offer for offers in adgate_offers.values() for offer in offers])
            else:
                available_offers.extend(adgate_offers.get(category, []))

        # Limitar según el plan
        if current_plan['daily_limit'] != -1:
            available_offers = available_offers[:current_plan['daily_limit']]

        return available_offers

    def get_external_offers(self, plan_name):
        """Devuelve ofertas externas estructuradas para mostrar en el frontend."""
        plan_tasks = {
            'Free': {'reward_range': [0.10, 1.00]},
            'Starter': {'reward_range': [0.10, 2.00]},
            'Pro': {'reward_range': [0.10, 5.00]},
            'Elite': {'reward_range': [0.10, 20.00]}
        }
        current_plan = plan_tasks.get(plan_name, plan_tasks['Free'])
        reward = round(random.uniform(*current_plan['reward_range']), 2)

        return [
            {
                'id': 'monlix-app-setup',
                'provider': 'Monlix',
                'title': 'Configura tu app o sitio para monetización',
                'description': 'Registra una app o un enlace público para empezar a conectar ofertas de monetización.',
                'reward': reward,
                'url': 'https://publisher.monlix.com/apps/new',
                'category': 'app_monetization',
                'payout_type': 'Revisa panel',
                'requires_deployment': True,
                'platform': 'Monlix'
            },
            {
                'id': 'adgate-demo-offer',
                'provider': 'AdGate Media',
                'title': 'Oferta demo de anuncios',
                'description': 'Integra un anuncio o campaña publicitaria para probar el flujo.',
                'reward': round(reward + 0.20, 2),
                'url': 'https://adgatemedia.com/videos/123',
                'category': 'videos',
                'payout_type': 'Revisa panel',
                'requires_deployment': False,
                'platform': 'AdGate Media'
            }
        ]

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def complete(self, request, pk=None):
        """Marca una tarea como completada."""
        try:
            task = self.get_object()
            if task.task_type in ('goal', 'review'):
                return Response(
                    {
                        'error': (
                            'Esta tarea no tiene una acción disponible. '
                            'Completa una tarea activa de video, encuesta o Pixabay.'
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
            if task.task_type == 'referral':
                task = Task.objects.select_for_update().get(
                    pk=task.pk,
                    user=request.user,
                )
                if task.status != 'pending':
                    return Response(
                        {'error': 'La tarea ya fue completada.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

            watched_seconds = None
            if task.task_type == 'video':
                watched_seconds = request.data.get('watched_seconds')
                required_duration = get_video_task_required_seconds(task.content_data)

                if watched_seconds is None:
                    return Response(
                        {'error': 'Se requiere el tiempo de visualización para completar la tarea de video.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                try:
                    watched_seconds = int(watched_seconds)
                except (TypeError, ValueError):
                    return Response(
                        {'error': 'El tiempo de visualización debe ser un número.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                if watched_seconds < required_duration:
                    return Response(
                        {'error': f'Necesitas ver el video al menos {required_duration} segundos para completar la tarea.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )
            elif task.task_type in ['referral', 'social']:
                required_referrals = (
                    REFERRAL_GOAL_COUNT if task.task_type == 'referral' else 5
                )
                if task.task_type == 'social' and isinstance(task.content_data, dict):
                    required_referrals = task.content_data.get('required_referrals', required_referrals)

                current_referrals = self.get_user_referral_count(request.user)
                if current_referrals < required_referrals:
                    return Response(
                        {
                            'error': (
                                f'Necesitas al menos {required_referrals} referidos para completar esta tarea. '
                                f'Tienes {current_referrals}.'
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

            if task.complete_task(watched_seconds=watched_seconds):
                if task.task_type == 'survey' and isinstance(request.data, dict):
                    survey_responses = request.data.get('survey_responses') or {}
                    if survey_responses:
                        self.save_survey_preferences(request.user, survey_responses)

                return Response({'message': 'Tarea completada exitosamente'})
            return Response(
                {'error': 'No se pudo completar la tarea'},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    @action(detail=False, methods=['get'])
    def daily_tasks(self, request):
        """Obtener o generar las tareas diarias del usuario."""
        try:
            # Verificar autenticación
            if not request.user.is_authenticated:
                return Response(
                    {'error': 'Usuario no autenticado'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # Obtener o crear el plan del usuario
            user_plan, _created = UserPlan.objects.get_or_create(
                user=request.user,
                defaults={
                    'plan_name': 'Free',
                    'is_active': True,
                    'daily_tasks': 3,
                    'bonus_percentage': 0,
                    'weekly_withdrawal_limit': WEEKLY_WITHDRAWAL_LIMIT
                }
            )

            if not user_plan.is_active:
                return Response(
                    {'error': 'No tienes un plan activo.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            
            # Verificar si hay tareas expiradas y eliminarlas
            Task.objects.filter(
                user=request.user,
                expires_at__lt=timezone.now()
            ).delete()
            self.sync_referral_goal_task(request.user)

            if self.user_profile_is_complete(request.user):
                Task.objects.filter(
                    user=request.user,
                    status='pending',
                    task_type='profile'
                ).delete()

            today = timezone.localdate()
            should_generate_tasks = user_plan.daily_tasks_generated_on != today
            free_tasks_disabled = (
                user_plan.plan_name == 'Free'
                and os.getenv('DISABLE_AUTO_TASKS', '0').lower() in ('1', 'true', 'yes')
            )
            if free_tasks_disabled:
                should_generate_tasks = False
            elif not should_generate_tasks:
                plan_definition = PlanDefinition.objects.filter(
                    name=user_plan.plan_name,
                    is_active=True,
                ).first()
                configured_types = [
                    line.strip()
                    for line in (plan_definition.task_types or '').splitlines()
                    if line.strip()
                ] if plan_definition else []
                pending_goal_exists = Task.objects.filter(
                    user=request.user,
                    task_type='referral',
                    status='pending',
                    content_data__referral_goal=REFERRAL_GOAL_MARKER,
                ).exists()
                completed_goal_exists = Task.objects.filter(
                    user=request.user,
                    task_type='referral',
                    status='completed',
                    content_data__referral_goal=REFERRAL_GOAL_MARKER,
                ).exists()
                if (
                    'referral' in configured_types
                    and not pending_goal_exists
                    and not completed_goal_exists
                    and self.get_user_referral_count(request.user) < REFERRAL_GOAL_COUNT
                ):
                    should_generate_tasks = True

            if should_generate_tasks:
                generated_tasks = self.generate_plan_daily_tasks(request.user, user_plan)
                Task.objects.filter(
                    user=request.user,
                    status='pending',
                ).exclude(pk__in=[task.pk for task in generated_tasks]).delete()
                user_plan.daily_tasks_generated_on = today
                user_plan.save(update_fields=['daily_tasks_generated_on'])
            
            # Obtener las tareas
            tasks = self.get_queryset().exclude(task_type__in=['goal', 'review'])
            serializer = self.get_serializer(tasks, many=True)

            plan_features = []
            plan_task_types = []
            plan_definition = PlanDefinition.objects.filter(name=user_plan.plan_name, is_active=True).first()
            if plan_definition:
                raw_features = plan_definition.features or ''
                if isinstance(raw_features, str):
                    plan_features = [line.strip() for line in raw_features.splitlines() if line.strip()]
                elif isinstance(raw_features, (list, tuple)):
                    plan_features = [str(item).strip() for item in raw_features if str(item).strip()]

                raw_task_types = plan_definition.task_types or ''
                if isinstance(raw_task_types, str):
                    plan_task_types = [line.strip() for line in raw_task_types.splitlines() if line.strip()]
                elif isinstance(raw_task_types, (list, tuple)):
                    plan_task_types = [str(item).strip() for item in raw_task_types if str(item).strip()]

            video_tasks_expected = 0
            if plan_definition:
                video_tasks_expected = self.get_plan_video_quota(
                    plan_definition,
                    user_plan.daily_tasks,
                    plan_task_types,
                )
            video_tasks_available = Task.objects.filter(
                user=request.user,
                task_type='video',
                created_at__date=timezone.localdate(),
            ).count()
            pending_referral_goal = Task.objects.filter(
                user=request.user,
                task_type='referral',
                status='pending',
                content_data__referral_goal=REFERRAL_GOAL_MARKER,
            ).exists()
            pixabay_image_tasks_expected = 0
            if 'like' in plan_task_types and not free_tasks_disabled:
                pixabay_image_tasks_expected = max(
                    0,
                    user_plan.daily_tasks
                    - video_tasks_expected
                    - int(pending_referral_goal),
                )
            pixabay_image_tasks_available = Task.objects.filter(
                user=request.user,
                task_type='like',
                content_data__platform='Pixabay',
                content_data__media_type='image',
                created_at__date=timezone.localdate(),
            ).count()

            return Response({
                'tasks': serializer.data,
                'plan_info': {
                    'name': user_plan.plan_name,
                    'daily_tasks': user_plan.daily_tasks,
                    'bonus_percentage': user_plan.bonus_percentage,
                    'weekly_withdrawal_limit': WEEKLY_WITHDRAWAL_LIMIT,
                    'features': plan_features,
                    'task_types': plan_task_types,
                    'video_tasks_expected': video_tasks_expected,
                    'video_tasks_available': video_tasks_available,
                    'pixabay_image_tasks_expected': pixabay_image_tasks_expected,
                    'pixabay_image_tasks_available': pixabay_image_tasks_available,
                    'pixabay_api_configured': bool(settings.PIXABAY_API_KEY),
                }
            })
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    def parse_iso8601_duration(self, duration):
        """Convierte una duración ISO 8601 a segundos."""
        if not duration or not duration.startswith('PT'):
            return 0

        hours = minutes = seconds = 0
        current_number = ''

        for char in duration[2:]:
            if char.isdigit():
                current_number += char
            else:
                if char == 'H':
                    hours = int(current_number or 0)
                elif char == 'M':
                    minutes = int(current_number or 0)
                elif char == 'S':
                    seconds = int(current_number or 0)
                current_number = ''

        return hours * 3600 + minutes * 60 + seconds

    def get_youtube_video_task(self, user, query='BoostMe tutorial'):
        """Busca un video en YouTube y devuelve los datos para crear una tarea de video."""
        api_key = getattr(settings, 'YOUTUBE_API_KEY', None)
        if not api_key:
            return None

        used_video_ids = set(
            task.content_data.get('video_id')
            for task in Task.objects.filter(user=user, task_type='video')
            if task.content_data and isinstance(task.content_data, dict) and task.content_data.get('video_id')
        )

        try:
            search_terms = [
                query,
                'motivational short',
                'productivity tips video',
                'quick learn clip',
                'creative habit video'
            ]
            selected_query = random.choice(search_terms)
            search_query = parse.quote(selected_query)
            search_url = (
                f"https://www.googleapis.com/youtube/v3/search?part=snippet&type=video&maxResults=10"
                f"&q={search_query}&key={api_key}"
            )
            with urllib_request.urlopen(search_url, timeout=10) as response:
                data = json.load(response)

            items = data.get('items') or []
            if not items:
                return None

            random.shuffle(items)
            for video_item in items:
                video_id = video_item.get('id', {}).get('videoId')
                snippet = video_item.get('snippet', {})
                title = snippet.get('title', 'Video recomendado')
                description = snippet.get('description', '')

                if not video_id or video_id in used_video_ids:
                    continue

                details_url = (
                    f"https://www.googleapis.com/youtube/v3/videos?part=contentDetails,snippet&id={video_id}&key={api_key}"
                )
                with urllib_request.urlopen(details_url, timeout=10) as response:
                    details_data = json.load(response)

                detail_items = details_data.get('items') or []
                if not detail_items:
                    continue

                detail = detail_items[0]
                content_details = detail.get('contentDetails', {})
                duration_seconds = self.parse_iso8601_duration(content_details.get('duration'))
                if not duration_seconds:
                    continue

                required_seconds = get_required_video_watch_seconds(duration_seconds)
                return {
                    'task_type': 'video',
                    'description': 'Disfruta de un contenido breve e inspirador para avanzar en RiseMe.',
                    'boost_reward': 5.00,
                    'content_type': 'video',
                    'content_url': f'https://www.youtube.com/watch?v={video_id}',
                    'content_data': {
                        'duration': required_seconds,
                        'original_duration': duration_seconds,
                        'platform': 'YouTube',
                        'video_id': video_id,
                        'title': title,
                        'description': description
                    },
                    'action_type': 'watch',
                    'action_url': f'https://www.youtube.com/watch?v={video_id}',
                    'simulated_action': 'video',
                    'simulated_content': title
                }

            return None
        except Exception:
            return None

    def get_youtube_video_tasks(self, user, count):
        """Fetches several distinct videos with one search and one details request."""
        api_key = getattr(settings, 'YOUTUBE_API_KEY', None)
        if count <= 0:
            return []
        if not api_key:
            logger.error('YOUTUBE_API_KEY is not configured; video tasks omitted for user %s', user.pk)
            return []

        used_video_ids = {
            task.content_data.get('video_id')
            for task in Task.objects.filter(user=user, task_type='video')
            if isinstance(task.content_data, dict) and task.content_data.get('video_id')
        }

        try:
            search_url = (
                'https://www.googleapis.com/youtube/v3/search?part=snippet&type=video'
                f'&maxResults={min(50, max(10, count * 2))}'
                f'&q={parse.quote(random.choice(["BoostMe tutorial", "motivational short", "productivity tips video"]))}'
                f'&key={api_key}'
            )
            with urllib_request.urlopen(search_url, timeout=10) as response:
                search_data = json.load(response)

            candidates = [
                item for item in (search_data.get('items') or [])
                if item.get('id', {}).get('videoId')
                and item['id']['videoId'] not in used_video_ids
            ]
            video_ids = [item['id']['videoId'] for item in candidates]
            if not video_ids:
                return []

            details_url = (
                'https://www.googleapis.com/youtube/v3/videos?part=contentDetails,snippet'
                f'&id={",".join(video_ids)}&key={api_key}'
            )
            with urllib_request.urlopen(details_url, timeout=10) as response:
                details_data = json.load(response)

            videos = []
            for item in details_data.get('items') or []:
                video_id = item.get('id')
                duration = self.parse_iso8601_duration(
                    item.get('contentDetails', {}).get('duration')
                )
                if not video_id or not duration:
                    continue

                title = item.get('snippet', {}).get('title') or 'Video recomendado'
                url = f'https://www.youtube.com/watch?v={video_id}'
                required_seconds = get_required_video_watch_seconds(duration)
                videos.append({
                    'task_type': 'video',
                    'description': 'Mira este video breve para completar tu tarea diaria.',
                    'boost_reward': 5.00,
                    'content_type': 'video',
                    'content_url': url,
                    'content_data': {
                        'duration': required_seconds,
                        'original_duration': duration,
                        'platform': 'YouTube',
                        'video_id': video_id,
                        'title': title,
                    },
                    'action_type': 'watch',
                    'action_url': url,
                    'simulated_action': 'video',
                    'simulated_content': title,
                })
                if len(videos) >= count:
                    break
            return videos
        except (urllib_error.URLError, TimeoutError, ValueError, KeyError) as error:
            logger.exception('Error fetching daily YouTube videos for user %s', user.pk)
            return []

    def get_pixabay_video_tasks(self, user, count, search_term):
        """Return Pixabay videos, reusing cached search results for 24 hours."""
        if count <= 0:
            return []

        now = timezone.now()
        cached_results = PixabayVideoCache.objects.filter(query=search_term).first()
        if cached_results and cached_results.fetched_at > now - timezone.timedelta(hours=24):
            videos = cached_results.videos
        else:
            api_key = getattr(settings, 'PIXABAY_API_KEY', None)
            if not api_key:
                logger.error('PIXABAY_API_KEY is not configured; Pixabay videos omitted for user %s', user.pk)
                return []

            params = parse.urlencode({
                'key': api_key,
                'q': search_term,
                'per_page': 50,
                'safesearch': 'true',
            })
            search_url = f'https://pixabay.com/api/videos/?{params}'
            try:
                with urllib_request.urlopen(search_url, timeout=10) as response:
                    search_data = json.load(response)

                videos = []
                for item in search_data.get('hits') or []:
                    video_id = item.get('id')
                    video_files = item.get('videos') or {}
                    video_file = (
                        video_files.get('medium')
                        or video_files.get('small')
                        or video_files.get('tiny')
                        or video_files.get('large')
                    )
                    video_url = video_file.get('url') if isinstance(video_file, dict) else None
                    if not video_id or not video_url or not video_url.startswith('https://'):
                        continue

                    videos.append({
                        'video_id': str(video_id),
                        'title': item.get('tags') or 'Video de Pixabay',
                        'author': item.get('user') or 'Pixabay',
                        'source_url': item.get('pageURL') or 'https://pixabay.com/videos/',
                        'video_url': video_url,
                        'thumbnail_url': video_file.get('thumbnail'),
                        'original_duration': int(item.get('duration') or 0),
                    })

                PixabayVideoCache.objects.update_or_create(
                    query=search_term,
                    defaults={'videos': videos, 'fetched_at': now},
                )
            except (urllib_error.URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
                logger.warning(
                    'Could not fetch Pixabay videos for user %s (%s).',
                    user.pk,
                    type(error).__name__,
                )
                return []

        used_video_ids = {
            task.content_data.get('video_id')
            for task in Task.objects.filter(user=user, task_type='video')
            if isinstance(task.content_data, dict)
            and task.content_data.get('platform') == 'Pixabay'
            and task.content_data.get('video_id')
        }
        available_videos = [
            video for video in videos
            if video.get('video_id') not in used_video_ids
        ]
        random.shuffle(available_videos)

        return [
            {
                'task_type': 'video',
                'description': 'Mira este video de Pixabay para completar tu tarea diaria.',
                'boost_reward': 5.00,
                'content_type': 'video',
                'content_url': video['video_url'],
                'content_data': {
                    'duration': get_required_video_watch_seconds(video['original_duration']),
                    'original_duration': video['original_duration'],
                    'platform': 'Pixabay',
                    'video_id': video['video_id'],
                    'title': video['title'],
                    'author': video['author'],
                    'source_url': video['source_url'],
                    'thumbnail_url': video['thumbnail_url'],
                },
                'action_type': 'watch',
                'action_url': video['video_url'],
                'simulated_action': 'video',
                'simulated_content': video['title'],
            }
            for video in available_videos[:count]
        ]

    def get_pixabay_image_tasks(self, user, count, search_term):
        """Return temporary Pixabay image results, cached for 24 hours."""
        if count <= 0:
            return []

        now = timezone.now()
        cached_results = PixabayImageCache.objects.filter(query=search_term).first()
        if (
            cached_results
            and cached_results.images
            and cached_results.fetched_at > now - timezone.timedelta(hours=24)
        ):
            images = cached_results.images
        elif (
            cached_results
            and not cached_results.images
            and cached_results.fetched_at > now - timezone.timedelta(minutes=5)
        ):
            return []
        else:
            api_key = getattr(settings, 'PIXABAY_API_KEY', None)
            if not api_key:
                logger.error('PIXABAY_API_KEY is not configured; Pixabay images omitted for user %s', user.pk)
                return []

            params = parse.urlencode({
                'key': api_key,
                'q': search_term,
                'per_page': 50,
                'image_type': 'photo',
                'safesearch': 'true',
            })
            search_url = f'https://pixabay.com/api/?{params}'
            try:
                with urllib_request.urlopen(search_url, timeout=10) as response:
                    search_data = json.load(response)

                images = []
                for item in search_data.get('hits') or []:
                    image_id = item.get('id')
                    image_url = item.get('webformatURL') or item.get('previewURL')
                    image_host = parse.urlparse(image_url).hostname if image_url else None
                    if (
                        not image_id
                        or not image_url
                        or not image_url.startswith('https://')
                        or not image_host
                        or not (image_host == 'pixabay.com' or image_host.endswith('.pixabay.com'))
                    ):
                        continue

                    source_url = item.get('pageURL') or 'https://pixabay.com/'
                    if not source_url.startswith('https://pixabay.com/'):
                        source_url = 'https://pixabay.com/'

                    images.append({
                        'image_id': str(image_id),
                        'title': item.get('tags') or 'Imagen de Pixabay',
                        'author': item.get('user') or 'Pixabay',
                        'source_url': source_url,
                        'image_url': image_url,
                    })

                if images:
                    PixabayImageCache.objects.update_or_create(
                        query=search_term,
                        defaults={'images': images, 'fetched_at': now},
                    )
                else:
                    PixabayImageCache.objects.update_or_create(
                        query=search_term,
                        defaults={'images': [], 'fetched_at': now},
                    )
                    logger.warning(
                        'Pixabay returned no usable images for query %s.',
                        search_term,
                    )
            except (
                urllib_error.URLError,
                TimeoutError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
            ) as error:
                logger.warning(
                    'Could not fetch Pixabay images for user %s (%s).',
                    user.pk,
                    type(error).__name__,
                )
                return []

        used_image_ids = {
            task.content_data.get('image_id')
            for task in Task.objects.filter(user=user, task_type='like')
            if isinstance(task.content_data, dict)
            and task.content_data.get('platform') == 'Pixabay'
            and task.content_data.get('media_type') == 'image'
            and task.content_data.get('image_id')
        }
        available_images = [
            image for image in images
            if image.get('image_id') not in used_image_ids
        ]
        if not available_images:
            available_images = list(images)
        random.shuffle(available_images)

        return [
            {
                'task_type': 'like',
                'description': 'Dale me encanta a esta imagen para completar tu tarea diaria.',
                'boost_reward': 2.00,
                'content_type': 'image',
                'content_url': image['image_url'],
                'content_data': {
                    'platform': 'Pixabay',
                    'media_type': 'image',
                    'image_id': image['image_id'],
                    'title': image['title'],
                    'author': image['author'],
                    'source_url': image['source_url'],
                    'image_url': image['image_url'],
                },
                'action_type': 'like',
                'simulated_action': 'like',
                'simulated_content': image['title'],
            }
            for image in available_images[:count]
        ]

    def get_plan_video_quota(self, plan_definition, daily_quota, configured_types):
        if 'video' not in configured_types:
            return 0

        for feature in (plan_definition.features or '').splitlines():
            match = re.fullmatch(r'(\d+)\s+videos?\s+al\s+d[ií]a', feature.strip(), re.IGNORECASE)
            if match:
                return min(daily_quota, int(match.group(1)))

        return min(daily_quota, math.ceil(daily_quota * 0.6))

    def generate_plan_daily_tasks(self, user, user_plan):
        """Generate the plan quota from its configured task types in a shuffled order."""
        quota = max(1, user_plan.daily_tasks)
        plan_definition = PlanDefinition.objects.filter(
            name=user_plan.plan_name,
            is_active=True,
        ).first()
        if not plan_definition:
            raise RuntimeError(f'No hay tareas configuradas para el plan {user_plan.plan_name}.')

        configured_types = list(dict.fromkeys(
            line.strip()
            for line in (plan_definition.task_types or '').splitlines()
            if line.strip()
        ))
        valid_task_types = {task_type for task_type, _label in Task.TASK_TYPES}
        configured_types = [task_type for task_type in configured_types if task_type in valid_task_types]
        if not configured_types:
            raise RuntimeError(f'El plan {user_plan.plan_name} no tiene tipos de tareas válidos configurados.')

        video_count = self.get_plan_video_quota(plan_definition, quota, configured_types)
        referral_task = self.get_referral_goal_task_for_plan(user, configured_types)
        referral_task_count = int(referral_task is not None)
        image_count = (
            max(0, quota - video_count - referral_task_count)
            if 'like' in configured_types
            else 0
        )
        video_tasks = []
        if video_count:
            youtube_candidates = self.get_youtube_video_tasks(user, video_count)
            youtube_target = math.ceil(video_count / 2)
            pixabay_target = video_count - youtube_target
            pixabay_search_term = random.choice(PIXABAY_VIDEO_SEARCH_TERMS)
            pixabay_candidates = (
                self.get_pixabay_video_tasks(user, video_count, pixabay_search_term)
                if pixabay_target
                else []
            )
            youtube_count = min(youtube_target, len(youtube_candidates))
            pixabay_count = min(pixabay_target, len(pixabay_candidates))
            youtube_tasks = youtube_candidates[:youtube_count]
            pixabay_tasks = pixabay_candidates[:pixabay_count]
            missing_count = video_count - len(youtube_tasks) - len(pixabay_tasks)

            if missing_count and pixabay_target == 0:
                pixabay_candidates = self.get_pixabay_video_tasks(
                    user,
                    video_count,
                    pixabay_search_term,
                )

            if missing_count:
                extra_youtube = youtube_candidates[
                    youtube_count:youtube_count + missing_count
                ]
                youtube_tasks.extend(extra_youtube)
                missing_count -= len(extra_youtube)

            if missing_count:
                pixabay_tasks.extend(
                    pixabay_candidates[pixabay_count:pixabay_count + missing_count]
                )

            video_tasks = youtube_tasks + pixabay_tasks

        image_tasks = []
        if image_count:
            image_tasks = self.get_pixabay_image_tasks(
                user,
                image_count,
                random.choice(PIXABAY_IMAGE_SEARCH_TERMS),
            )[:image_count]

        if len(video_tasks) < video_count:
            logger.warning(
                'Plan %s for user %s requested %s videos but received %s from YouTube and Pixabay; filling the quota with configured tasks.',
                user_plan.plan_name,
                user.pk,
                video_count,
                len(video_tasks),
            )

        non_video_types = [
            task_type for task_type in configured_types
            if task_type not in ('video', 'like', 'referral', 'goal', 'review')
        ]
        if self.user_profile_is_complete(user):
            non_video_types = [task_type for task_type in non_video_types if task_type != 'profile']

        remaining_count = (
            quota - len(video_tasks) - len(image_tasks) - referral_task_count
        )
        if remaining_count and not non_video_types:
            logger.warning(
                'Plan %s for user %s could not fill %s daily task slots with available providers.',
                user_plan.plan_name,
                user.pk,
                remaining_count,
            )
            remaining_count = 0

        non_video_tasks = []
        shuffled_types = non_video_types[:]
        random.shuffle(shuffled_types)
        for index in range(remaining_count):
            task_type = shuffled_types[index % len(shuffled_types)]
            if task_type == 'survey':
                task_data = self.get_platform_survey_task(user) or {
                    'task_type': 'survey',
                    'description': 'Completa una encuesta breve de RiseMe.',
                    'boost_reward': 6.00,
                    'content_type': 'survey',
                    'content_data': {},
                    'action_type': 'survey',
                }
            elif task_type in ('referral', 'social'):
                required_referrals = REFERRAL_GOAL_COUNT if task_type == 'referral' else 5
                task_data = {
                    'task_type': task_type,
                    'description': f'Invita a {required_referrals} personas con tu enlace de referidos.',
                    'boost_reward': 8.00,
                    'content_type': 'text',
                    'content_data': {'required_referrals': required_referrals},
                    'action_type': task_type,
                }
            elif task_type == 'review':
                task_data = {
                    'task_type': 'review',
                    'description': 'Comparte una reseña breve de tu experiencia con RiseMe.',
                    'boost_reward': 8.00,
                    'content_type': 'text',
                    'action_type': 'review',
                }
            elif task_type == 'goal':
                task_data = {
                    'task_type': 'goal',
                    'description': 'Activa un objetivo y registra tu avance.',
                    'boost_reward': 8.00,
                    'content_type': 'text',
                    'action_type': 'goal',
                }
            elif task_type == 'profile':
                task_data = {
                    'task_type': 'profile',
                    'description': 'Completa tu perfil para mejorar tu cuenta.',
                    'boost_reward': 3.00,
                    'content_type': 'profile',
                    'action_type': 'profile',
                }
            else:
                task_data = {
                    'task_type': task_type,
                    'description': (
                        'Revisa tu panel y el progreso de tu cuenta.'
                        if task_type == 'dashboard'
                        else 'Completa esta actividad desde tu panel RiseMe.'
                    ),
                    'boost_reward': 4.00,
                    'content_type': 'text',
                    'action_type': task_type,
                }
            non_video_tasks.append(task_data)

        daily_task_data = video_tasks + image_tasks + non_video_tasks
        if isinstance(referral_task, dict):
            daily_task_data.append(referral_task)
        random.shuffle(daily_task_data)
        expires_at = timezone.now() + timezone.timedelta(days=1)
        with transaction.atomic():
            created_tasks = []
            if isinstance(referral_task, Task):
                created_tasks.append(referral_task)
            for task_data in daily_task_data:
                content_data = task_data.get('content_data') or {}
                if task_data['task_type'] == 'video':
                    content_data = {
                        **content_data,
                        'duration': get_video_task_required_seconds(content_data),
                    }
                created_tasks.append(Task.objects.create(
                    user=user,
                    task_type=task_data['task_type'],
                    boost_reward=task_data['boost_reward'],
                    description=task_data['description'],
                    content_type=task_data.get('content_type'),
                    content_url=task_data.get('content_url'),
                    content_data=content_data,
                    action_type=task_data.get('action_type', task_data['task_type']),
                    action_url=task_data.get('action_url', task_data.get('content_url')),
                    simulated_action=task_data.get('simulated_action', task_data['task_type']),
                    simulated_content=task_data.get('simulated_content', ''),
                    expires_at=None if task_data.get('persistent') else expires_at,
                ))
            return created_tasks

    @action(detail=False, methods=['post'])
    def generate_daily(self, request):
        """Generar nuevas tareas diarias."""
        try:
            user_plan = UserPlan.objects.get(user=request.user)
            if user_plan.is_active:
                today = timezone.localdate()
                if user_plan.daily_tasks_generated_on == today:
                    return Response(
                        {'message': 'Las tareas de hoy ya están generadas.'},
                        status=status.HTTP_200_OK
                    )
                if (
                    user_plan.plan_name == 'Free'
                    and os.getenv('DISABLE_AUTO_TASKS', '0').lower() in ('1', 'true', 'yes')
                ):
                    return Response(
                        {'message': 'La generación automática de tareas está desactivada.'},
                        status=status.HTTP_200_OK
                    )

                generated_tasks = self.generate_plan_daily_tasks(request.user, user_plan)
                request.user.tasks.filter(
                    status='pending',
                ).exclude(pk__in=[task.pk for task in generated_tasks]).delete()
                user_plan.daily_tasks_generated_on = today
                user_plan.save(update_fields=['daily_tasks_generated_on'])
                return Response({'message': 'Tareas diarias generadas'})
            return Response(
                {'error': 'No tienes un plan activo'},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    @action(detail=False, methods=['get'])
    def adgate_tasks(self, request):
        """Obtener tareas de AdGate Media según el plan del usuario."""
        try:
            user_plan = UserPlan.objects.get(user=request.user)
            
            # Obtener tareas de AdGate según el plan
            adgate_tasks = self.get_adgate_tasks(user_plan.plan_name)
            
            offers = self.get_external_offers(user_plan.plan_name)

            plan_task_types = []
            plan_definition = PlanDefinition.objects.filter(name=user_plan.plan_name, is_active=True).first()
            if plan_definition:
                raw_task_types = plan_definition.task_types or ''
                if isinstance(raw_task_types, str):
                    plan_task_types = [line.strip() for line in raw_task_types.splitlines() if line.strip()]
                elif isinstance(raw_task_types, (list, tuple)):
                    plan_task_types = [str(item).strip() for item in raw_task_types if str(item).strip()]

            return Response({
                'tasks': adgate_tasks,
                'offers': offers,
                'plan_info': {
                    'name': user_plan.plan_name,
                    'daily_limit': self.get_adgate_tasks(user_plan.plan_name).__len__() if user_plan.plan_name != 'Elite' else 'Ilimitadas',
                    'categories': self.get_adgate_tasks(user_plan.plan_name)[0]['category'] if adgate_tasks else [],
                    'task_types': plan_task_types
                }
            })
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    def user_profile_is_complete(self, user):
        """Determina si el usuario ya tiene información útil en su perfil."""
        profile_fields = [
            getattr(user, 'bio', None),
            getattr(user, 'country', None),
            getattr(user, 'city', None),
            getattr(user, 'phone', None),
            getattr(user, 'photo', None),
        ]
        for field in profile_fields:
            if field is None:
                continue
            if isinstance(field, str):
                if field.strip():
                    return True
            elif hasattr(field, 'name'):
                if getattr(field, 'name', None):
                    return True
            elif field:
                return True
        return False

    def generate_free_tasks(self, user):
        """Genera tareas de onboarding y demo para el plan Free.

        Agrega solo las tareas que falten para el usuario, preservando las tareas pendientes existentes.
        Esto permite crear un nuevo video si el usuario ya completó el anterior.
        """
        try:
            pending_types = set(user.tasks.filter(status='pending').values_list('task_type', flat=True))
            used_types = set(user.tasks.filter(status__in=['completed', 'expired']).values_list('task_type', flat=True))
            preferences = getattr(user, 'task_preferences', {}) or {}
            preferred_task_types = set(preferences.get('preferred_task_types', []))

            video_task = self.get_youtube_video_task(user, query='BoostMe tutorial') or {
                'task_type': 'video',
                'description': 'Sumérgete en un contenido breve y motivador para avanzar en RiseMe.',
                'boost_reward': 5.00,
                'content_type': 'video',
                'content_url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                'content_data': {'duration': VIDEO_REQUIRED_SECONDS, 'video_id': 'dQw4w9WgXcQ'},
                'simulated_action': 'video',
                'simulated_content': 'Inspírate con este video de bienvenida.'
            }

            survey_task = self.get_platform_survey_task(user) or {
                'task_type': 'survey',
                'description': 'Completa una encuesta breve de intereses para desbloquear más contenido.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta rápida de la plataforma',
                    'questions': [
                        {
                            'id': 'q1',
                            'question': '¿Con qué frecuencia usas RiseMe?',
                            'type': 'single_choice',
                            'options': ['Todos los días', 'Varias veces a la semana', 'Una vez a la semana', 'Menos de una vez a la semana']
                        },
                        {
                            'id': 'q2',
                            'question': '¿Qué característica te gusta más?',
                            'type': 'single_choice',
                            'options': ['Tareas', 'Recompensas', 'Progreso', 'Referidos']
                        },
                        {
                            'id': 'q3',
                            'question': '¿Qué mejorarías en RiseMe?',
                            'type': 'text',
                            'options': []
                        }
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta de preferencias.'
            }

            user_plan = UserPlan.objects.get(user=user)
            plan_definition = PlanDefinition.objects.filter(name=user_plan.plan_name, is_active=True).first()
            allowed_task_types = None
            if plan_definition and plan_definition.task_types:
                allowed_task_types = [line.strip() for line in str(plan_definition.task_types).splitlines() if line.strip()]

            base_tasks = []
            if not self.user_profile_is_complete(user) and (allowed_task_types is None or 'profile' in allowed_task_types):
                base_tasks.append({
                    'task_type': 'profile',
                    'description': 'Completa tu perfil para activar tu cuenta en RiseMe.',
                    'boost_reward': 3.00,
                    'content_type': 'profile',
                    'content_url': 'https://boostme.test/profile',
                    'simulated_action': 'profile',
                    'simulated_content': 'Completa tu perfil y prepara tu primer progreso.'
                })

            candidate_tasks = [
                {
                    'task_type': 'referral',
                    'description': 'Invita a 10 personas con tu enlace de referidos y gana 8 Boost cuando lo completes.',
                    'boost_reward': 8.00,
                    'content_type': 'text',
                    'content_url': None,
                    'content_data': {'required_referrals': REFERRAL_GOAL_COUNT},
                    'simulated_action': 'referral',
                    'simulated_content': 'Comparte tu enlace de referido con tus amigos y gana Boost.'
                },
                video_task,
                survey_task,
                {
                    'task_type': 'dashboard',
                    'description': 'Explora tu panel para ver tu progreso y activar tu siguiente meta.',
                    'boost_reward': 4.00,
                    'content_type': 'text',
                    'content_url': None,
                    'simulated_action': 'dashboard',
                    'simulated_content': 'Explora tu panel para ver tus avances.'
                },
                {
                    'task_type': 'review',
                    'description': 'Activa tu primer objetivo y marca tu primera meta.',
                    'boost_reward': 8.00,
                    'content_type': 'text',
                    'content_url': None,
                    'simulated_action': 'goal',
                    'simulated_content': 'Activa un objetivo para empezar a acumular Boost.'
                }
            ]

            for task in candidate_tasks:
                if allowed_task_types is None or task['task_type'] in allowed_task_types:
                    base_tasks.append(task)

            free_tasks = []
            for task in base_tasks:
                if task['task_type'] in used_types:
                    continue
                free_tasks.append(task)

            if preferred_task_types:
                preferred_order = []
                if 'video' in preferred_task_types:
                    preferred_order.append(video_task)
                if 'survey' in preferred_task_types:
                    preferred_order.append(survey_task)
                if 'referral' in preferred_task_types:
                    preferred_order.append(next(task for task in free_tasks if task['task_type'] == 'referral'))
                if 'goal' in preferred_task_types:
                    preferred_order.append(next(task for task in free_tasks if task['task_type'] == 'review'))

                if preferred_order:
                    free_tasks = [task for task in preferred_order if task] + [task for task in free_tasks if task not in preferred_order]

            if survey_task is None:
                free_tasks = [task for task in free_tasks if task['task_type'] != 'survey']

            created_tasks = []
            for task_data in free_tasks:
                if task_data['task_type'] in pending_types or task_data['task_type'] in used_types:
                    continue
                task = Task.objects.create(
                    user=user,
                    task_type=task_data['task_type'],
                    boost_reward=task_data['boost_reward'],
                    description=task_data['description'],
                    content_type=task_data.get('content_type'),
                    content_url=task_data.get('content_url'),
                    content_data=task_data.get('content_data', {}),
                    action_type=task_data.get('action_type', task_data.get('simulated_action', 'survey')),
                    action_url=task_data.get('action_url', task_data.get('content_url')),
                    simulated_action=task_data.get('simulated_action', ''),
                    simulated_content=task_data.get('simulated_content', ''),
                    expires_at=timezone.now() + timezone.timedelta(hours=24)
                )
                created_tasks.append(task)

            if len(created_tasks) < 10:
                fallback_rewards = {
                    'video': 5.00,
                    'dashboard': 4.00,
                    'survey': 6.00,
                    'profile': 3.00,
                    'review': 8.00,
                }
                for task_type in ['profile', 'referral', 'video', 'survey', 'dashboard', 'review']:
                    if task_type == 'profile' and self.user_profile_is_complete(user):
                        continue
                    if task_type in used_types or task_type in pending_types:
                        continue
                    if any(existing.task_type == task_type for existing in created_tasks):
                        continue
                    fallback_task = Task.objects.create(
                        user=user,
                        task_type=task_type,
                        boost_reward=fallback_rewards.get(task_type, 4.00),
                        description='Tarea de rotación gratuita para mantener el feed activo.',
                        content_type='text',
                        content_url=None,
                        content_data={},
                        action_type=task_type,
                        action_url=None,
                        simulated_action=task_type,
                        simulated_content='Tarea de rotación gratuita.',
                        expires_at=timezone.now() + timezone.timedelta(hours=24)
                    )
                    created_tasks.append(fallback_task)
                    if len(created_tasks) >= 10:
                        break
        except Exception as e:
            raise e

    def get_platform_survey_task(self, user):
        """Crear una tarea interna de encuesta definida por la plataforma."""
        surveys = [
            {
                'task_type': 'survey',
                'description': 'Responde esta encuesta breve para ayudarnos a mejorar RiseMe.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 01 - RiseMe',
                    'questions': [
                        {'id': 'q1', 'question': '¿Con qué frecuencia usas RiseMe?', 'type': 'single_choice', 'options': ['Todos los días', 'Varias veces a la semana', 'Una vez a la semana', 'Menos de una vez a la semana']},
                        {'id': 'q2', 'question': '¿Qué característica de RiseMe valoras más?', 'type': 'single_choice', 'options': ['Tareas', 'Recompensas', 'Referidos', 'Progreso']},
                        {'id': 'q3', 'question': '¿Qué mejorarías en RiseMe?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 01'
            },
            {
                'task_type': 'survey',
                'description': 'Ayúdanos a mejorar la plataforma respondiendo esta breve encuesta.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 02 - Satisfacción',
                    'questions': [
                        {'id': 'q1', 'question': '¿Qué tan fácil te resulta usar RiseMe?', 'type': 'single_choice', 'options': ['Muy fácil', 'Fácil', 'Regular', 'Difícil']},
                        {'id': 'q2', 'question': '¿Qué contenido te gustaría ver más?', 'type': 'single_choice', 'options': ['Tareas', 'Videos', 'Recompensas', 'Referidos']},
                        {'id': 'q3', 'question': '¿Alguna sugerencia adicional?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 02'
            },
            {
                'task_type': 'survey',
                'description': 'Comparte tu opinión en esta encuesta corta.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 03 - Feedback',
                    'questions': [
                        {'id': 'q1', 'question': '¿Qué te motiva a usar RiseMe?', 'type': 'single_choice', 'options': ['Recompensas', 'Progreso', 'Retos', 'Referidos']},
                        {'id': 'q2', 'question': '¿Qué mejorarías primero?', 'type': 'single_choice', 'options': ['Interfaz', 'Tareas', 'Recompensas', 'Soporte']},
                        {'id': 'q3', 'question': 'Describe tu experiencia en una frase.', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 03'
            },
            {
                'task_type': 'survey',
                'description': 'Ayúdanos a entender mejor tus intereses.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 04 - Intereses',
                    'questions': [
                        {'id': 'q1', 'question': '¿Qué tipo de contenido prefieres?', 'type': 'single_choice', 'options': ['Videos', 'Tutoriales', 'Retos', 'Recompensas']},
                        {'id': 'q2', 'question': '¿Qué te gustaría lograr con RiseMe?', 'type': 'single_choice', 'options': ['Ganancias', 'Progreso', 'Métricas', 'Recompensas']},
                        {'id': 'q3', 'question': '¿Qué te falta hoy?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 04'
            },
            {
                'task_type': 'survey',
                'description': 'Tu opinión nos ayuda a mejorar la experiencia.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 05 - Experiencia',
                    'questions': [
                        {'id': 'q1', 'question': '¿Qué tan claro te parece el panel?', 'type': 'single_choice', 'options': ['Muy claro', 'Claro', 'Regular', 'Confuso']},
                        {'id': 'q2', 'question': '¿Qué mejora priorizarías?', 'type': 'single_choice', 'options': ['Diseño', 'Rapidez', 'Tareas', 'Soporte']},
                        {'id': 'q3', 'question': '¿Qué destacarías de RiseMe?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 05'
            },
            {
                'task_type': 'survey',
                'description': 'Ayúdanos a elegir nuevas mejoras para RiseMe.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 06 - Mejoras',
                    'questions': [
                        {'id': 'q1', 'question': '¿Qué te gustaría ver mejorado?', 'type': 'single_choice', 'options': ['Interfaz', 'Recompensas', 'Retos', 'Reportes']},
                        {'id': 'q2', 'question': '¿Qué haría RiseMe más útil para ti?', 'type': 'single_choice', 'options': ['Más retos', 'Más videos', 'Más recompensas', 'Más métricas']},
                        {'id': 'q3', 'question': '¿Hay algo que quieras compartir?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 06'
            },
            {
                'task_type': 'survey',
                'description': 'Comparte tu opinión para mantener RiseMe relevante.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 07 - Relevancia',
                    'questions': [
                        {'id': 'q1', 'question': '¿Cuánto te aporta RiseMe?', 'type': 'single_choice', 'options': ['Mucho', 'Algo', 'Poco', 'Nada']},
                        {'id': 'q2', 'question': '¿Qué te hace volver?', 'type': 'single_choice', 'options': ['Recompensas', 'Progreso', 'Retos', 'Referidos']},
                        {'id': 'q3', 'question': '¿Qué cambiarías para volver más?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 07'
            },
            {
                'task_type': 'survey',
                'description': 'Ayúdanos a entender tu ritmo de uso.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 08 - Ritmo',
                    'questions': [
                        {'id': 'q1', 'question': '¿Con qué frecuencia vuelves a RiseMe?', 'type': 'single_choice', 'options': ['Diario', 'Varias veces por semana', 'Semanal', 'Rara vez']},
                        {'id': 'q2', 'question': '¿Qué te frena a usarlo más?', 'type': 'single_choice', 'options': ['Tiempo', 'Motivación', 'Interfaz', 'Falta de recompensas']},
                        {'id': 'q3', 'question': '¿Qué te gustaría que cambiara?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 08'
            },
            {
                'task_type': 'survey',
                'description': 'Ayúdanos a descubrir qué te motiva más.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 09 - Motivación',
                    'questions': [
                        {'id': 'q1', 'question': '¿Qué te motiva más?', 'type': 'single_choice', 'options': ['Recompensas', 'Retos', 'Progreso', 'Referidos']},
                        {'id': 'q2', 'question': '¿Qué te haría usarla más?', 'type': 'single_choice', 'options': ['Nuevos retos', 'Más recompensas', 'Más feedback', 'Mejor interfaz']},
                        {'id': 'q3', 'question': '¿Qué te gustaría recibir más?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 09'
            },
            {
                'task_type': 'survey',
                'description': 'Cierra esta ronda con una última opinión breve.',
                'boost_reward': 6.00,
                'content_type': 'survey',
                'content_url': None,
                'content_data': {
                    'survey_title': 'Encuesta 10 - Cierre',
                    'questions': [
                        {'id': 'q1', 'question': '¿Qué tan satisfecho estás con RiseMe?', 'type': 'single_choice', 'options': ['Muy satisfecho', 'Satisfecho', 'Neutral', 'Insatisfecho']},
                        {'id': 'q2', 'question': '¿Qué deberíamos mejorar?', 'type': 'single_choice', 'options': ['Nada', 'Tareas', 'Recompensas', 'Soporte']},
                        {'id': 'q3', 'question': '¿Tienes algún mensaje final?', 'type': 'text', 'options': []}
                    ]
                },
                'action_type': 'survey',
                'action_url': None,
                'simulated_action': 'survey',
                'simulated_content': 'Encuesta 10'
            }
        ]
        existing_survey_titles = [
            task.content_data.get('survey_title')
            for task in Task.objects.filter(user=user, task_type='survey')
            if task.content_data and isinstance(task.content_data, dict) and task.content_data.get('survey_title')
        ]

        seen_titles = set(existing_survey_titles)
        available_surveys = [
            survey for survey in surveys
            if survey['content_data']['survey_title'] not in seen_titles
        ]

        if available_surveys:
            return random.choice(available_surveys)

        return None

class TaskCompletionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet para ver el historial de tareas completadas.
    Solo permite operaciones de lectura (GET).
    """
    serializer_class = TaskCompletionSerializer
    permission_classes = [IsAuthenticated]
    queryset = TaskCompletion.objects.all()

    def get_queryset(self):
        return TaskCompletion.objects.filter(user=self.request.user)

    @action(detail=False, methods=['get'])
    def streak_info(self, request):
        """Obtener información sobre la racha actual del usuario."""
        try:
            latest_completion = self.get_queryset().order_by('-completed_at').first()
            if latest_completion:
                return Response({
                    'current_streak': latest_completion.streak_count,
                    'last_completion': latest_completion.completed_at
                })
            return Response({
                'current_streak': 0,
                'last_completion': None
            })
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )
