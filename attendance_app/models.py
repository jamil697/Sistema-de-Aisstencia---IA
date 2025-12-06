from django.db import models
from django.contrib.auth.models import User

class Teacher(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='teacher_profile')
    full_name = models.CharField(max_length=100)

    def __str__(self):
        return self.full_name


class Classroom(models.Model):
    name = models.CharField(max_length=100)  # Ej: "Aula 201", "Laboratorio Fisica I"

    def __str__(self):
        return self.name


class Course(models.Model):
    name = models.CharField(max_length=100)  # Ej: "Matemática", "Física I"
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name="courses")
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name="courses")

    def __str__(self):
        return self.name


class Student(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    student_id = models.CharField(max_length=50, unique=True)
    photo = models.ImageField(upload_to='student_photos/')
    face_encoding = models.JSONField(null=True, blank=True)
    courses = models.ManyToManyField(Course, related_name="students")

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.student_id})"


class StudentImage(models.Model):
    """
    Múltiples fotos por estudiante.
    """
    student = models.ForeignKey(Student, related_name='images', on_delete=models.CASCADE)
    image = models.ImageField(upload_to='student_photos/')
    face_encoding = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        base = f"{self.student} - {self.image.name}"
        return base


class AttendanceSession(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='sessions')
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE)
    date = models.DateField(auto_now_add=True)
    start_time = models.TimeField(auto_now_add=True)
    end_time = models.TimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.course.name} - {self.date} ({'Activa' if self.is_active else 'Cerrada'})"


class AttendanceRecord(models.Model):
    """
    Registro diario por estudiante **y curso**.
    (Permite varios cursos el mismo día)
    """
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='attendances')
    date = models.DateField(auto_now_add=False)
    time = models.TimeField(auto_now_add=False)
    status = models.CharField(max_length=10, choices=[('PRESENTE','PRESENTE'),('FALTO','FALTO')])
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='attendances', null=True, blank=True)

    class Meta:
        unique_together = ('student', 'date', 'course')  # <- CAMBIO CLAVE

    def __str__(self):
        return f"{self.student} - {self.date} - {self.status} - {self.course}"


class AttendanceSessionRecord(models.Model):
    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name='records')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='session_attendances')
    status = models.CharField(max_length=10, choices=[('PRESENTE','PRESENTE'),('FALTO','FALTO')])

    class Meta:
        unique_together = ('session','student')

    def __str__(self):
        return f"{self.student} - {self.session.date} - {self.status}"
