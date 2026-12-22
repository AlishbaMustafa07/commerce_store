import pyotp
import requests
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.workspaces.models import Membership, Role, Workspace

from . import emails, serializers as s, tokens
from .models import get_profile

User = get_user_model()
DAY = 86400


class PublicAuthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


def jwt_for(user):
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def create_user_with_workspace(email, password=None, verified=False):
    user = User.objects.create_user(username=email, email=email, password=password)
    profile = get_profile(user)
    profile.email_verified = verified
    profile.save(update_fields=["email_verified"])
    ws = Workspace.objects.create(name="My workspace")  # a solo seller starts with one workspace
    Membership.objects.create(user=user, workspace=ws, role=Role.OWNER)
    return user


def check_otp(profile, otp):
    return bool(otp) and pyotp.TOTP(profile.totp_secret).verify(otp, valid_window=1)


class RegisterView(PublicAuthView):
    serializer_class = s.RegisterSerializer
    def post(self, request):
        ser = s.RegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"]
        if not User.objects.filter(username=email).exists():
            user = create_user_with_workspace(email, ser.validated_data["password"])
            emails.send_verification_email(user, tokens.make_verify_token(user))
        # Same answer either way, so the form cannot be used to discover registered emails.
        return Response({"detail": "Check your email to verify your account."}, status=status.HTTP_201_CREATED)


class VerifyEmailView(PublicAuthView):
    serializer_class = s.TokenSerializer
    def post(self, request):
        ser = s.TokenSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user, _ = tokens.read_token(ser.validated_data["token"], tokens.VERIFY_SALT, 3 * DAY)
        if not user:
            return Response({"detail": "Invalid or expired link."}, status=400)
        profile = get_profile(user)
        profile.email_verified = True
        profile.save(update_fields=["email_verified"])
        return Response({"detail": "Email verified."})


class LoginView(PublicAuthView):
    serializer_class = s.LoginSerializer
    def post(self, request):
        ser = s.LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        user = authenticate(username=d["email"].strip().lower(), password=d["password"])
        if not user or not user.is_active:
            return Response({"detail": "Wrong email or password."}, status=401)
        profile = get_profile(user)
        if not profile.email_verified:
            return Response({"detail": "Verify your email first."}, status=403)
        if profile.totp_enabled:
            otp = d.get("otp", "")
            if not otp:
                return Response({"two_factor_required": True}, status=200)
            if not check_otp(profile, otp):
                return Response({"detail": "Wrong code."}, status=401)
        return Response(jwt_for(user))


class GoogleLoginView(PublicAuthView):
    serializer_class = s.GoogleSerializer
    def post(self, request):
        ser = s.GoogleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if not settings.GOOGLE_CLIENT_ID:
            return Response({"detail": "Google login is not configured."}, status=503)
        try:
            r = requests.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": ser.validated_data["id_token"]}, timeout=10)
            info = r.json() if r.ok else {}
        except requests.RequestException:
            return Response({"detail": "Could not reach Google."}, status=502)
        if info.get("aud") != settings.GOOGLE_CLIENT_ID or str(info.get("email_verified")).lower() != "true":
            return Response({"detail": "Invalid Google token."}, status=401)
        email = info["email"].lower()
        user = User.objects.filter(username=email).first() or create_user_with_workspace(email, verified=True)
        profile = get_profile(user)
        if not profile.email_verified:
            profile.email_verified = True
            profile.save(update_fields=["email_verified"])
        if profile.totp_enabled:
            otp = request.data.get("otp", "")
            if not otp:
                return Response({"two_factor_required": True})
            if not check_otp(profile, otp):
                return Response({"detail": "Wrong code."}, status=401)
        return Response(jwt_for(user))


class ResetRequestView(PublicAuthView):
    serializer_class = s.EmailSerializer
    def post(self, request):
        ser = s.EmailSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = User.objects.filter(username=ser.validated_data["email"].strip().lower()).first()
        if user:
            emails.send_reset_email(user, tokens.make_reset_token(user))
        return Response({"detail": "If that email exists, a reset link was sent."})


class ResetConfirmView(PublicAuthView):
    serializer_class = s.ResetConfirmSerializer
    def post(self, request):
        ser = s.ResetConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user, data = tokens.read_token(ser.validated_data["token"], tokens.RESET_SALT, DAY)
        if not user or data.get("h") != user.password[-12:]:
            return Response({"detail": "Invalid or expired link."}, status=400)
        try:
            validate_password(ser.validated_data["password"], user=user)
        except DjangoValidationError as e:
            return Response({"password": list(e.messages)}, status=400)
        user.set_password(ser.validated_data["password"])
        user.save()
        return Response({"detail": "Password changed."})


class MeView(APIView):
    def get(self, request):
        p = get_profile(request.user)
        return Response({"id": request.user.pk, "email": request.user.email, "email_verified": p.email_verified, "two_factor": p.totp_enabled, "is_staff": request.user.is_staff})


class TwoFactorSetupView(APIView):
    """Step 1: create a secret and show it (as an otpauth URI for a QR code)."""
    def post(self, request):
        p = get_profile(request.user)
        if p.totp_enabled:
            return Response({"detail": "Two-step login is already on."}, status=400)
        p.totp_secret = pyotp.random_base32()
        p.save(update_fields=["totp_secret"])
        uri = pyotp.TOTP(p.totp_secret).provisioning_uri(name=request.user.email, issuer_name="Listing Platform")
        return Response({"secret": p.totp_secret, "otpauth_uri": uri})


class TwoFactorEnableView(APIView):
    """Step 2: confirm with a code from the app."""
    serializer_class = s.CodeSerializer
    def post(self, request):
        ser = s.CodeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        p = get_profile(request.user)
        if not p.totp_secret or not check_otp(p, ser.validated_data["code"]):
            return Response({"detail": "Wrong code."}, status=400)
        p.totp_enabled = True
        p.save(update_fields=["totp_enabled"])
        return Response({"detail": "Two-step login is on."})


class TwoFactorDisableView(APIView):
    serializer_class = s.CodeSerializer
    def post(self, request):
        ser = s.CodeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        p = get_profile(request.user)
        if not p.totp_enabled or not check_otp(p, ser.validated_data["code"]):
            return Response({"detail": "Wrong code."}, status=400)
        p.totp_enabled = False
        p.totp_secret = ""
        p.save(update_fields=["totp_enabled", "totp_secret"])
        return Response({"detail": "Two-step login is off."})
