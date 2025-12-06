# recognition.py

import face_recognition, numpy as np
from attendance_app.models import Student, StudentImage

def _gather_all_encodings():
    """
    Reúne todos los encodings disponibles:
    - Student.face_encoding (legacy, si existe)
    - StudentImage.face_encoding para cada imagen extra
    Devuelve:
        db_encodings: [np.ndarray, ...]
        db_students:  [Student, ...] (paralelo a db_encodings)
    """
    db_encodings = []
    db_students = []

    # Prefetch para eficiencia
    students = Student.objects.all().prefetch_related('images')

    for s in students:
        # Legacy
        if s.face_encoding:
            try:
                enc = np.array(s.face_encoding, dtype=np.float32)
                if enc.ndim == 1 and enc.size == 128:  # 128 para face_recognition
                    db_encodings.append(enc)
                    db_students.append(s)
            except Exception:
                pass

        # Múltiples
        for simg in s.images.all():
            if simg.face_encoding:
                try:
                    enc = np.array(simg.face_encoding, dtype=np.float32)
                    if enc.ndim == 1 and enc.size == 128:
                        db_encodings.append(enc)
                        db_students.append(s)
                except Exception:
                    pass

    return db_encodings, db_students


def recognize_from_image_file(image_array, tolerance=0.5):
    """
    Recibe una imagen (array) con 0..N rostros.
    Para cada rostro encontrado:
      - Compara contra TODOS los encodings guardados (legacy + múltiples).
      - Devuelve la mejor coincidencia si la distancia <= tolerance.

    Retorna:
        (full_name, matched_student, best_distance)
        o (None, None, None) si no hay match.
    """
    face_locations = face_recognition.face_locations(image_array)
    face_encodings = face_recognition.face_encodings(image_array, face_locations)

    if not face_encodings:
        return None, None, None

    db_encodings, db_students = _gather_all_encodings()

    if len(db_encodings) == 0:
        return None, None, None

    db_encodings = np.vstack(db_encodings)  # (M, 128)

    # Puedes decidir: ¿devolver el primer match o el mejor entre todos los rostros?
    # Aquí dejamos el comportamiento más parecido al tuyo: retornamos el primer rostro que haga match.
    for encoding in face_encodings:
        distances = face_recognition.face_distance(db_encodings, encoding)
        if len(distances) == 0:
            continue

        best_idx = int(np.argmin(distances))
        best_distance = float(distances[best_idx])

        if best_distance <= tolerance:
            matched_student = db_students[best_idx]
            full_name = f"{matched_student.first_name} {matched_student.last_name}"
            return full_name, matched_student, best_distance

    # Si ningún rostro cumplió el umbral
    return None, None, None
