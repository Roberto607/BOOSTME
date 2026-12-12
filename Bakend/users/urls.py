from django.urls import path
from users import views

urlpatterns = [
    # Autenticación
    path('register/', views.RegisterView.as_view(), name='register'),
    path('login/', views.LoginView.as_view(), name='login'),
    path('google-auth/', views.GoogleAuthView.as_view(), name='google-auth'),
    path('logout/', views.LogoutView.as_view(), name='logout'),
    path('token/refresh/', views.CustomTokenRefreshView.as_view(), name='token_refresh'),
    
    # Verificación de email
    path('verify-email/<uidb64>/<token>/', views.EmailVerificationView.as_view(), name='verify_email'),
    path('resend-verification/', views.ResendVerificationView.as_view(), name='resend_verification'),
    path('verify-wallet/', views.VerifyWalletSignatureView.as_view(), name='verify_wallet'),
    
    # Contraseña
    path('forgot-password/', views.ForgotPasswordView.as_view(), name='forgot_password'),
    path('reset-password/<uidb64>/<token>/', views.ResetPasswordView.as_view()),
    
    # Perfil y estado
    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('status/', views.UserStatusView.as_view(), name='user-status'),
    path('contact/', views.ContactView.as_view(), name='contact'),
    
    # Transacciones
    path('deposit/', views.DepositView.as_view(), name='deposit'),
    path('withdraw/', views.WithdrawView.as_view(), name='withdraw'),
    
    # Planes
    path('activate-plan/', views.ActivatePlanView.as_view(), name='activate-plan'),
    path(
        'plan-payment-invoices/',
        views.PlanPaymentInvoiceView.as_view(),
        name='plan-payment-invoice-create',
    ),
    path(
        'plan-payment-invoices/<uuid:invoice_id>/',
        views.PlanPaymentInvoiceStatusView.as_view(),
        name='plan-payment-invoice-status',
    ),
    path(
        'plan-payment-invoices/<uuid:invoice_id>/receipt/',
        views.PlanPaymentReceiptView.as_view(),
        name='plan-payment-invoice-receipt',
    ),
]

