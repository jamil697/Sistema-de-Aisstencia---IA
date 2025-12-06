from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.models import User
from models import Teacher

@receiver(post_save, sender=User)
def create_teacher_profile(sender, instance, created, **kwargs):
    if created:
        Teacher.objects.create(user=instance, full_name=instance.get_full_name() or instance.username)

@receiver(post_save, sender=User)
def save_teacher_profile(sender, instance, **kwargs):
    if hasattr(instance, 'teacher_profile'):
        instance.teacher_profile.save()
