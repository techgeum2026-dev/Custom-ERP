import uuid

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.contrib.auth.hashers import make_password
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class TimeStampedSoftDeleteModel(models.Model):
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)
	deleted_at = models.DateTimeField(null=True, blank=True)

	class Meta:
		abstract = True

	def soft_delete(self):
		self.deleted_at = timezone.now()
		self.save(update_fields=['deleted_at', 'updated_at'])


class UserManager(BaseUserManager):
	use_in_migrations = True

	def create_user(self, email, password=None, **extra_fields):
		if not email:
			raise ValueError('Email is required.')

		email = self.normalize_email(email).lower()
		user = self.model(email=email, **extra_fields)

		if password:
			user.set_password(password)
		else:
			user.set_unusable_password()
			user.password_hash = None

		user.save(using=self._db)
		return user

	def create_superuser(self, email, password, **extra_fields):
		extra_fields.setdefault('is_staff', True)
		extra_fields.setdefault('is_superuser', True)
		extra_fields.setdefault('is_verified', True)
		extra_fields.setdefault('is_active', True)

		if extra_fields.get('is_staff') is not True:
			raise ValueError('Superuser must have is_staff=True.')
		if extra_fields.get('is_superuser') is not True:
			raise ValueError('Superuser must have is_superuser=True.')

		return self.create_user(email=email, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, TimeStampedSoftDeleteModel):
	id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
	email = models.EmailField(unique=True, db_index=True)
	password_hash = models.CharField(max_length=255, null=True, blank=True)
	full_name = models.CharField(max_length=255)
	is_verified = models.BooleanField(default=False)
	is_active = models.BooleanField(default=True)
	is_staff = models.BooleanField(default=False)

	USERNAME_FIELD = 'email'
	REQUIRED_FIELDS = ['full_name']

	objects = UserManager()

	class Meta:
		db_table = 'users'
		indexes = [models.Index(fields=['email'])]

	def __str__(self):
		return self.email

	def set_password(self, raw_password):
		hashed_password = make_password(raw_password, hasher='bcrypt_sha256')
		self.password = hashed_password
		self.password_hash = hashed_password


class Organization(TimeStampedSoftDeleteModel):
	id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
	name = models.CharField(max_length=255)
	slug = models.SlugField(max_length=255, unique=True)
	owner_user = models.ForeignKey('User', on_delete=models.PROTECT, related_name='owned_organizations')

	class Meta:
		db_table = 'organizations'
		indexes = [models.Index(fields=['slug'])]

	def __str__(self):
		return self.name

	def save(self, *args, **kwargs):
		if not self.slug:
			self.slug = slugify(self.name)
		super().save(*args, **kwargs)


class Membership(TimeStampedSoftDeleteModel):
	ROLE_OWNER = 'owner'
	ROLE_ADMIN = 'admin'
	ROLE_MEMBER = 'member'
	ROLE_CHOICES = [
		(ROLE_OWNER, 'Owner'),
		(ROLE_ADMIN, 'Admin'),
		(ROLE_MEMBER, 'Member'),
	]

	id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
	user = models.ForeignKey('User', on_delete=models.CASCADE, related_name='memberships')
	organization = models.ForeignKey('Organization', on_delete=models.CASCADE, related_name='memberships')
	role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_MEMBER)

	class Meta:
		db_table = 'memberships'
		constraints = [
			models.UniqueConstraint(fields=['user', 'organization'], name='uniq_user_org_membership'),
		]
		indexes = [
			models.Index(fields=['organization', 'role']),
			models.Index(fields=['user']),
		]

	def __str__(self):
		return f'{self.user.email} - {self.organization.slug} ({self.role})'
