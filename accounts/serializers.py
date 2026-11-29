from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import User


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])

    class Meta:
        model = User
        # `role` is deliberately NOT a field: nobody can self-register as a doctor.
        fields = ["id", "username", "password", "email", "first_name", "last_name", "phone"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        return User.objects.create_user(role=User.Role.PATIENT, **validated_data)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "phone", "role"]
        read_only_fields = fields

class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(help_text="The refresh token to invalidate.")