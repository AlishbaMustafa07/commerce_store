from django.urls import path

from . import views as v

urlpatterns = [
    path("auth/register/", v.RegisterView.as_view()),
    path("auth/verify-email/", v.VerifyEmailView.as_view()),
    path("auth/login/", v.LoginView.as_view()),
    path("auth/google/", v.GoogleLoginView.as_view()),
    path("auth/reset-password/", v.ResetRequestView.as_view()),
    path("auth/reset-password/confirm/", v.ResetConfirmView.as_view()),
    path("auth/me/", v.MeView.as_view()),
    path("auth/2fa/setup/", v.TwoFactorSetupView.as_view()),
    path("auth/2fa/enable/", v.TwoFactorEnableView.as_view()),
    path("auth/2fa/disable/", v.TwoFactorDisableView.as_view()),
]
