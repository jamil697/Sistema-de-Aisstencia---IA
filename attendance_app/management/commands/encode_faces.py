from django.core.management.base import BaseCommand
from django.db.models import Q
from attendance_app.models import Student, StudentImage
import face_recognition

class Command(BaseCommand):
    help = (
        "Genera encodings faciales. Por defecto SOLO procesa encodings faltantes. "
        "Usa --force para recalcular existentes. Puedes filtrar por estudiante."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Recalcula encodings aunque ya existan.",
        )
        parser.add_argument(
            "--sid",
            type=str,
            help="Procesa solo el estudiante con student_id dado.",
        )
        parser.add_argument(
            "--pk",
            type=int,
            help="Procesa solo el estudiante con PK dado.",
        )
        parser.add_argument(
            "--images-only",
            action="store_true",
            help="Procesa únicamente StudentImage.",
        )
        parser.add_argument(
            "--students-only",
            action="store_true",
            help="Procesa únicamente Student (foto principal).",
        )
        parser.add_argument(
            "--detector",
            type=str,
            default="hog",
            choices=["hog", "cnn"],
            help="Detector para face_locations (hog|cnn). Por defecto hog.",
        )

    def handle(self, *args, **options):
        force = options["force"]
        only_images = options["images_only"]
        only_students = options["students_only"]
        sid = options.get("sid")
        pk = options.get("pk")
        detector = options["detector"]

        if only_images and only_students:
            self.stdout.write(self.style.ERROR("No uses --images-only y --students-only a la vez."))
            return

        # ========= Selección de estudiantes (filtro único) =========
        student_filter = Q()
        if sid:
            student_filter &= Q(student_id=sid)
        if pk:
            student_filter &= Q(pk=pk)

        # ========= Procesar Student.photo (legacy, 1 a 1) =========
        ok = 0
        fail = 0

        if not only_images:
            if force:
                students_qs = Student.objects.exclude(photo="").filter(student_filter)
            else:
                students_qs = Student.objects.exclude(photo="").filter(student_filter, face_encoding__isnull=True)

            for s in students_qs:
                try:
                    image = face_recognition.load_image_file(s.photo.path)
                    # Usar el detector elegido
                    boxes = face_recognition.face_locations(image, model=detector)
                    encs = face_recognition.face_encodings(image, boxes)
                    if len(encs) > 0:
                        s.face_encoding = encs[0].tolist()
                        s.save(update_fields=["face_encoding"])
                        ok += 1
                        self.stdout.write(self.style.SUCCESS(f"[Student] Encoding generado: {s}"))
                    else:
                        fail += 1
                        self.stdout.write(self.style.WARNING(f"[Student] No se encontró rostro para {s}"))
                except Exception as e:
                    fail += 1
                    self.stdout.write(self.style.ERROR(f"[Student] Error con {s}: {e}"))

        # ========= Procesar StudentImage (N por estudiante) =========
        if not only_students:
            if force:
                imgs_qs = StudentImage.objects.exclude(image="").select_related("student")
                if sid or pk:
                    imgs_qs = imgs_qs.filter(student__in=Student.objects.filter(student_filter))
            else:
                imgs_qs = StudentImage.objects.filter(face_encoding__isnull=True).exclude(image="").select_related("student")
                if sid or pk:
                    imgs_qs = imgs_qs.filter(student__in=Student.objects.filter(student_filter))

            for si in imgs_qs:
                try:
                    image = face_recognition.load_image_file(si.image.path)
                    boxes = face_recognition.face_locations(image, model=detector)
                    encs = face_recognition.face_encodings(image, boxes)
                    if len(encs) > 0:
                        si.face_encoding = encs[0].tolist()
                        si.save(update_fields=["face_encoding"])
                        ok += 1
                        self.stdout.write(self.style.SUCCESS(
                            f"[StudentImage] Encoding generado: {si.student} - {si.image.name}"
                        ))
                    else:
                        fail += 1
                        self.stdout.write(self.style.WARNING(
                            f"[StudentImage] No se encontró rostro para {si.student} - {si.image.name}"
                        ))
                except Exception as e:
                    fail += 1
                    self.stdout.write(self.style.ERROR(
                        f"[StudentImage] Error con {si.student} - {si.image.name}: {e}"
                    ))

        self.stdout.write(self.style.SUCCESS(f"Listo. OK={ok}, FAIL={fail}"))
