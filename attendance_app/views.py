# attendance_app/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponse, StreamingHttpResponse
import base64, cv2, numpy as np, json, csv, re, time, requests
from django.views.decorators.csrf import csrf_exempt
from .utils.recognition import recognize_from_image_file
from .models import (
    AttendanceRecord, AttendanceSession, AttendanceSessionRecord,
    Student, Teacher, Course
)
from datetime import date, datetime, timedelta
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Count
from django.core.paginator import Paginator
from requests.auth import HTTPBasicAuth
from django.conf import settings
from collections import OrderedDict

# ----------------- Helpers -----------------

def _parse_course_from_referer(request):
    ref = request.META.get('HTTP_REFERER', '')
    m = re.search(r'/camera/(\d+)/', ref)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None

def _resolve_course_and_session(request, payload_student=None, payload_course_id=None, payload_session_id=None):
    """
    Intenta resolver (course, session) en el siguiente orden:
    1) payload_session_id -> session.course
    2) payload_course_id
    3) sesión activa del docente autenticado que contenga al estudiante
    4) referer /camera/<course_id>/
    """
    course = None
    session = None

    # 1) session_id directo
    if payload_session_id:
        try:
            session = AttendanceSession.objects.get(id=payload_session_id, is_active=True)
            course = session.course
            return course, session
        except AttendanceSession.DoesNotExist:
            pass

    # 2) course_id directo
    if payload_course_id:
        try:
            course = Course.objects.get(id=payload_course_id)
        except Course.DoesNotExist:
            course = None

    # 3) sesión activa del docente autenticado (si existe) y estudiante (opcional)
    user = getattr(request, 'user', None)
    teacher = getattr(user, 'teacher_profile', None) if user and user.is_authenticated else None
    if teacher:
        qs = AttendanceSession.objects.filter(teacher=teacher, is_active=True)
        if payload_student:
            qs = qs.filter(course__students=payload_student)
        active = qs.order_by('-date', '-start_time').first()
        if active:
            session = active
            course = course or active.course

    # 4) referer
    if not course:
        cid = _parse_course_from_referer(request)
        if cid:
            course = Course.objects.filter(id=cid).first()

    return course, session

def build_trends_context_for_teacher(request, teacher):
    """
    Igual que antes pero además incluye JSON serializado (strings) para usar en el template/JS.
    """
    today = timezone.localdate()
    start = today - timedelta(days=6)   # últimos 7 días

    # cursos del docente ordenados
    cursos = list(Course.objects.filter(teacher=teacher).order_by('name').values('id','name'))
    curso_ids = [c['id'] for c in cursos]

    # estudiantes por curso (dict curso_id -> count)
    students_count_qs = Course.objects.filter(id__in=curso_ids).annotate(nstudents=Count('students'))
    students_by_course = {c.id: c.nstudents for c in students_count_qs}

    # AttendanceRecord en rango (filtramos por fecha y cursos del teacher)
    ar_qs = AttendanceRecord.objects.filter(course__in=curso_ids, date__range=(start, today), status='PRESENTE')

    # 1) tendencia por curso: total presentes en 7 días por curso
    presents_by_course_qs = ar_qs.values('course_id').annotate(total=Count('id'))
    presents_by_course = {row['course_id']: row['total'] for row in presents_by_course_qs}

    days = 7
    trend_labels = []
    trend_values = []
    trend_tooltips = []
    for c in cursos:
        cid = c['id']
        total_present = presents_by_course.get(cid, 0)
        students_n = students_by_course.get(cid, 0) or 1
        possible = students_n * days
        percent = round((total_present / possible) * 100, 1) if possible else 0
        trend_labels.append(c['name'])
        trend_values.append(percent)
        trend_tooltips.append({'present': total_present, 'possible': possible, 'percent': percent})

    # 2) heatmap: matrix courses x days with % per day
    fechas = [start + timedelta(days=i) for i in range(7)]
    fechas_str = [d.strftime('%Y-%m-%d') for d in fechas]
    ar_by_course_date_qs = ar_qs.values('course_id','date').annotate(total=Count('id'))
    ar_by_course_date = {}
    for row in ar_by_course_date_qs:
        key = (row['course_id'], row['date'].strftime('%Y-%m-%d'))
        ar_by_course_date[key] = row['total']

    heat_labels = [c['name'] for c in cursos]
    heat_data = []
    heat_tooltips = []
    for c in cursos:
        row = []
        row_tool = []
        cid = c['id']
        students_n = students_by_course.get(cid, 0) or 1
        for f in fechas_str:
            presents = ar_by_course_date.get((cid, f), 0)
            pct = round((presents / students_n) * 100, 1) if students_n else 0
            row.append(pct)
            row_tool.append({'date': f, 'present': presents, 'students': students_n, 'percent': pct})
        heat_data.append(row)
        heat_tooltips.append(row_tool)

    # 3) ranking estudiantes más constantes — por defecto el primer curso si existe
    selected_course_id = int(request.GET.get('course_id') or (curso_ids[0] if curso_ids else 0))
    start_30 = today - timedelta(days=29)
    sessions_count = AttendanceSession.objects.filter(course_id=selected_course_id, date__range=(start_30, today)).count()

    student_att_qs = AttendanceRecord.objects.filter(
        course_id=selected_course_id,
        date__range=(start_30, today),
        status='PRESENTE'
    ).values('student_id').annotate(days_present=Count('id')).order_by('-days_present')[:8]

    top_students = []
    for s in student_att_qs:
        student_obj = Student.objects.filter(id=s['student_id']).first()
        pct = round((s['days_present'] / sessions_count) * 100, 1) if sessions_count else 0
        top_students.append({
            'id': s['student_id'],
            'name': str(student_obj) if student_obj else '',
            'days_present': s['days_present'],
            'percent': pct
        })

    # --- RETURN: listas + versiones JSON serializadas para JS ---
    return {
        'cursos': cursos,
        'trend_labels': trend_labels,
        'trend_values': trend_values,
        'trend_tooltips': trend_tooltips,
        'heat_labels': heat_labels,
        'heat_dates': [d.strftime('%d/%m') for d in fechas],
        'heat_data': heat_data,
        'heat_tooltips': heat_tooltips,
        'selected_course_id': selected_course_id,
        'top_students': top_students,
        'sessions_count': sessions_count,
        # JSON strings (para usar en JS con JSON.parse(...))
        'trend_labels_json': json.dumps(trend_labels),
        'trend_values_json': json.dumps(trend_values),
        'trend_tooltips_json': json.dumps(trend_tooltips),
        'heat_data_json': json.dumps(heat_data),
        'heat_dates_json': json.dumps([d.strftime('%d/%m') for d in fechas]),
        'heat_labels_json': json.dumps(heat_labels),
        'heat_tooltips_json': json.dumps(heat_tooltips),
    }


# ----------------- Páginas -----------------

def camera_page(request, course_id):
    selected_course = get_object_or_404(Course, id=course_id)
    return render(request, 'attendance_app/camera.html', {
        'course': selected_course,
        'selected_course': selected_course
    })

# Dashboard page (HTML)
def dashboard_page(request):
    return render(request, 'attendance_app/dashboard.html')

@login_required(login_url='login')
def dashboard_view(request):
    teacher = request.user.teacher_profile
    courses = Course.objects.filter(teacher=teacher)

    selected_course_id = request.GET.get('course')
    selected_course = None
    if selected_course_id:
        selected_course = Course.objects.filter(id=selected_course_id, teacher=teacher).first()

    # Métricas (opcional, dejadas como estaban)
    hoy = timezone.now().date()

    # contexto base (tus variables existentes)
    context = {
        'teacher': teacher,
        'courses': courses,
        'selected_course': selected_course,
        # si tienes otras variables (total_cursos, asistencias_hoy, etc.) asegúrate de agregarlas aquí
    }

    # Añadir tendencias al contexto (helper reutilizable)
    try:
        trends_ctx = build_trends_context_for_teacher(request, teacher)
        context.update(trends_ctx)
    except Exception as e:
        # para no romper el dashboard si hay algún fallo en cálculo de tendencias
        context.update({
            'cursos': [],
            'trend_labels': [],
            'trend_values': [],
            'trend_tooltips': [],
            'heat_labels': [],
            'heat_dates': [],
            'heat_data': [],
            'heat_tooltips': [],
            'selected_course_id': 0,
            'top_students': [],
            'sessions_count': 0,
        })

    # -------------------------
    # Info de la ÚLTIMA sesión
    # -------------------------
    last_session_info = None
    try:
        last_session = AttendanceSession.objects.filter(teacher=teacher).order_by('-date', '-start_time').select_related('course').first()
        if last_session:
            # contar presentes preferiblemente desde AttendanceSessionRecord (si existe relación 'records')
            try:
                presentes = last_session.records.filter(status='PRESENTE').count()
            except Exception:
                # fallback a AttendanceRecord por date+course si no existe records o falla
                presentes = AttendanceRecord.objects.filter(course=last_session.course, date=last_session.date, status='PRESENTE').count()

            total_alumnos = last_session.course.students.count() if last_session.course else 0

            # formato de fecha y horas
            fecha_str = last_session.date.strftime('%d/%m/%Y') if last_session.date else ''
            inicio_str = last_session.start_time.strftime('%H:%M') if getattr(last_session, 'start_time', None) else '-'
            fin_str = last_session.end_time.strftime('%H:%M') if getattr(last_session, 'end_time', None) else '-'
            horario_str = f"{inicio_str} — {fin_str}" if inicio_str != '-' or fin_str != '-' else '-'

            # porcentaje (seguro)
            percent = round((presentes / total_alumnos) * 100, 1) if total_alumnos else 0.0

            last_session_info = {
                'course_name': last_session.course.name if last_session.course else '—',
                'date': fecha_str,
                'present_count': presentes,
                'total_students': total_alumnos,
                'time_range': horario_str,
                'percent': percent,
                'is_active': getattr(last_session, 'is_active', False),
                'session_id': last_session.id,
            }
    except Exception:
        # no romper el dashboard en caso de error
        last_session_info = None

    # añadir al contexto
    context['last_session_info'] = last_session_info

    return render(request, 'attendance_app/dashboard.html', context)


# ----------------- Reconocimiento / APIs -----------------

@csrf_exempt
def recognize_view(request):
    """
    Extendido para:
    - guardar AttendanceRecord con course
    - si hay session activa o session_id -> crear/actualizar AttendanceSessionRecord
    Mantiene compatibilidad si client no envía course_id/session_id.
    """
    try:
        data = json.loads(request.body or '{}')
    except Exception:
        data = {}

    img_b64 = (data.get('image') or '')
    if ',' in img_b64:
        img_b64 = img_b64.split(',')[1]

    # decodificar imagen
    try:
        img_bytes = base64.b64decode(img_b64)
        nparr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    except Exception:
        return JsonResponse({'status': 'error', 'detail': 'invalid image'}, status=400)

    name, student, dist = recognize_from_image_file(img_rgb)
    if not student:
        return JsonResponse({'status':'unknown'})

    # Resolver course/session
    payload_course_id = data.get('course_id')
    payload_session_id = data.get('session_id')
    course, session = _resolve_course_and_session(
        request,
        payload_student=student,
        payload_course_id=payload_course_id,
        payload_session_id=payload_session_id
    )

    today = timezone.localdate()
    now_time = timezone.localtime().time()

    # AttendanceRecord por día+curso
    ar, created = AttendanceRecord.objects.get_or_create(
        student=student,
        date=today,
        course=course,  # puede ser None si no se pudo inferir (se mantiene compatibilidad)
        defaults={'time': now_time, 'status': 'PRESENTE'}
    )
    # opcional: actualizar hora si ya existía (no obligado)
    # if not created and not ar.time:
    #     ar.time = now_time; ar.save(update_fields=['time'])

    # AttendanceSessionRecord (si hay sesión resuelta)
    if session:
        AttendanceSessionRecord.objects.get_or_create(
            session=session,
            student=student,
            defaults={'status': 'PRESENTE'}
        )

    return JsonResponse({
        'status': 'found',
        'student_id': student.id,
        'name': str(student),
        'distance': dist,
        'attendance_created': created
    })


# API: devuelve lista de estudiantes + estado de asistencia de HOY PARA ESE CURSO
def attendance_status_api(request, course_id):
    if request.method != 'GET':
        return HttpResponseBadRequest('GET required')

    today = timezone.localdate()
    course = get_object_or_404(Course, id=course_id)
    students = course.students.all().order_by('first_name', 'last_name')

    result = []
    for s in students:
        ar = AttendanceRecord.objects.filter(student=s, date=today, course=course).first()  # <- filtra por curso
        status = ar.status if ar else 'FALTO'
        time_str = ar.time.strftime('%H:%M:%S') if (ar and ar.time) else None
        result.append({
            'id': s.id,
            'name': str(s),
            'photo_url': s.photo.url if s.photo else None,
            'status': status,
            'time': time_str
        })
    return JsonResponse({'students': result})


# API: marcar asistencia manualmente (POST)
@csrf_exempt
def mark_attendance_api(request):
    if request.method != 'POST':
        return HttpResponseBadRequest('POST required')
    try:
        data = json.loads(request.body or '{}')
        student_id = int(data.get('student_id'))
    except Exception:
        return JsonResponse({'status':'error','detail':'invalid payload'}, status=400)
    try:
        s = Student.objects.get(id=student_id)
    except Student.DoesNotExist:
        return JsonResponse({'status':'error','detail':'student not found'}, status=404)

    payload_course_id = data.get('course_id')
    payload_session_id = data.get('session_id')
    course, session = _resolve_course_and_session(
        request,
        payload_student=s,
        payload_course_id=payload_course_id,
        payload_session_id=payload_session_id
    )

    today = timezone.localdate()
    now_time = timezone.localtime().time()

    # Intentar obtener/crear AttendanceRecord con el course resuelto (si hay)
    ar, created = AttendanceRecord.objects.get_or_create(
        student=s,
        date=today,
        course=course,
        defaults={'time': now_time, 'status': 'PRESENTE'}
    )

    # Si no se creó (ya existía), nos aseguramos que su course/status/time reflejen lo esperado
    # Caso común: había un AttendanceRecord existente sin course (o con course distinto); lo arreglamos.
    if not created:
        need_save = False
        if ar.course is None and course is not None:
            ar.course = course
            need_save = True
        # si por alguna razón ar.course está distinto (muy raro), preferimos sobrescribir
        if ar.course is not None and course is not None and ar.course.id != course.id:
            ar.course = course
            need_save = True
        if ar.status != 'PRESENTE':
            ar.status = 'PRESENTE'
            need_save = True
        if not ar.time:
            ar.time = now_time
            need_save = True
        if need_save:
            ar.save(update_fields=['course','status','time'])

    # AttendanceSessionRecord (si hay sesión resuelta)
    if session:
        AttendanceSessionRecord.objects.get_or_create(
            session=session,
            student=s,
            defaults={'status': 'PRESENTE'}
        )

    resp = {
        'status': 'ok',
        'created': created,
        'student_id': s.id,
        'course_id': course.id if course else None,
        'attendance_id': ar.id,
        'attendance_course': ar.course.id if ar.course else None,
        'attendance_status': ar.status,
    }
    return JsonResponse(resp)


# ----------------- Export CSV -----------------

@login_required
def export_csv(request, course_id=None):
    response = HttpResponse(content_type='text/csv')

    if course_id:
        try:
            course = Course.objects.get(id=course_id)
        except Course.DoesNotExist:
            return HttpResponse("Curso no encontrado.", status=404)

        # Validación: docente dueño del curso
        teacher = getattr(request.user, 'teacher_profile', None)
        if teacher and course.teacher != teacher and not request.user.is_superuser:
            return HttpResponse("No tienes permiso para exportar este curso.", status=403)

        filename = f"asistencia_{course.name}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        records = AttendanceRecord.objects.filter(course=course).order_by('date', 'time')
    else:
        if not request.user.is_superuser:
            return HttpResponse("Solo el administrador puede exportar toda la asistencia.", status=403)
        response['Content-Disposition'] = 'attachment; filename="asistencia_general.csv"'
        records = AttendanceRecord.objects.all().order_by('course', 'date', 'time')

    writer = csv.writer(response)
    writer.writerow(['Curso', 'Docente', 'Salón', 'Estudiante', 'Código', 'Fecha', 'Hora', 'Estado'])
    for record in records:
        writer.writerow([
            record.course.name if record.course else '',
            record.course.teacher.user.get_full_name() if record.course and hasattr(record.course, 'teacher') else '',
            record.course.classroom.name if record.course and hasattr(record.course, 'classroom') else '',
            f"{record.student.first_name} {record.student.last_name}",
            record.student.student_id,
            record.date.strftime('%Y-%m-%d'),
            record.time.strftime('%H:%M:%S') if record.time else '',
            record.status
        ])
    return response

# ----------------- Navegación / Dashboard auxiliares -----------------

@login_required
def select_course_view(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    courses = Course.objects.filter(teacher=teacher)
    return render(request, 'attendance_app/select_course.html', {'courses': courses})

def camera_course_view(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    students = course.students.all()
    return render(request, 'attendance_app/camera.html', {'course': course, 'students': students})

@login_required
def redirect_after_login_view(request):
    user = request.user
    if hasattr(user, 'teacher_profile'):
        return redirect('dashboard')
    if hasattr(user, 'student_profile'):
        return redirect('student_dashboard')
    return redirect('login')

@login_required
def dashboard_cursos_view(request):
    teacher = request.user.teacher_profile
    cursos = Course.objects.filter(teacher=teacher)
    return render(request, 'attendance_app/dashboard_cursos.html', {'cursos': cursos,'user': request.user})

@login_required
def dashboard_estudiantes_view(request):
    # (Tu versión con búsqueda/paginación, la dejo igual pero con soporte a ?course=)
    teacher = getattr(request.user, 'teacher_profile', None)

    # cursos para mostrar en la UI (para las tarjetas)
    if request.user.is_superuser:
        courses = Course.objects.all().order_by('name')
    else:
        courses = Course.objects.filter(teacher=teacher).order_by('name') if teacher else Course.objects.none()

    # posible course filter desde querystring
    course_id = request.GET.get('course')
    selected_course = None
    if course_id:
        try:
            selected_course = Course.objects.filter(id=course_id).first()
        except Exception:
            selected_course = None

    # estudiantes base: si hay course seleccionado, mostramos solo sus estudiantes
    if selected_course:
        estudiantes = selected_course.students.only("id","student_id","first_name","last_name").order_by("last_name","first_name")
    else:
        estudiantes = Student.objects.only("id","student_id","first_name","last_name").order_by("-id")

    q = (request.GET.get("q") or "").strip()
    if q:
        tokens = [t for t in re.split(r"\s+", q) if t]
        for token in tokens:
            estudiantes = estudiantes.filter(
                Q(first_name__icontains=token) |
                Q(last_name__icontains=token) |
                Q(student_id__icontains=token)
            )
    try:
        page_size = int(request.GET.get("page_size", 10))
    except ValueError:
        page_size = 10
    if page_size not in (10, 25, 50):
        page_size = 10

    paginator = Paginator(estudiantes, page_size)
    page_number = request.GET.get("page")
    estudiantes_page = paginator.get_page(page_number)
    page_range = paginator.get_elided_page_range(
        number=estudiantes_page.number,
        on_each_side=1,
        on_ends=1,
    )
    ctx = {
        "estudiantes": estudiantes_page,
        "page_range": page_range,
        "page_size": page_size,
        "q": q,
        "courses": courses,
        "selected_course": selected_course,
    }
    if request.headers.get("HX-Request"):
        return render(request, "attendance_app/_students_table.html", ctx)
    return render(request, "attendance_app/dashboard_estudiantes.html", ctx)


@login_required
def dashboard_asistencias_view(request):
    teacher = request.user.teacher_profile
    cursos = Course.objects.filter(teacher=teacher)
    asistencias = AttendanceRecord.objects.filter(course__in=cursos).order_by('-date', '-time')[:50]
    return render(request, 'attendance_app/dashboard_asistencias.html', {'asistencias': asistencias})

@login_required
def dashboard_faltas_view(request):
    teacher = request.user.teacher_profile
    cursos = Course.objects.filter(teacher=teacher)
    hoy = timezone.localdate()
    estudiantes = Student.objects.filter(courses__in=cursos).distinct()
    faltas = [e for e in estudiantes if not AttendanceRecord.objects.filter(student=e, date=hoy, course__in=cursos).exists()]
    return render(request, 'attendance_app/dashboard_faltas.html', {'faltas': faltas})

# ----------------- Sesiones -----------------

@login_required
@csrf_exempt
def start_session(request):
    if request.method != 'POST':
        return HttpResponseBadRequest('POST required')

    teacher = getattr(request.user, 'teacher_profile', None)
    if teacher is None and not request.user.is_superuser:
        return JsonResponse({'status':'error','detail':'El usuario no tiene teacher_profile.'}, status=403)

    course_id = request.POST.get('course_id') or request.GET.get('course_id')
    if not course_id:
        return JsonResponse({'status':'error','detail':'course_id required'}, status=400)

    course = Course.objects.filter(id=course_id).first()
    if not course:
        return JsonResponse({'status':'error','detail':'Curso no encontrado.'}, status=404)

    if not request.user.is_superuser:
        if course.teacher_id != teacher.id:
            return JsonResponse({'status':'error','detail':'No eres el docente asignado a este curso.'}, status=403)

    # crea sesión
    session = AttendanceSession.objects.create(course=course, teacher=(teacher or course.teacher))
    return JsonResponse({'status': 'ok', 'session_id': session.id, 'date': str(session.date)})


@login_required
@csrf_exempt
def stop_session(request):
    if request.method != 'POST':
        return HttpResponseBadRequest('POST required')

    teacher = getattr(request.user, 'teacher_profile', None)
    if teacher is None and not request.user.is_superuser:
        return JsonResponse({'status':'error','detail':'El usuario no tiene teacher_profile.'}, status=403)

    session_id = request.POST.get('session_id') or request.GET.get('session_id')
    if not session_id:
        return JsonResponse({'status':'error','detail':'session_id required'}, status=400)

    session = AttendanceSession.objects.filter(id=session_id, is_active=True).first()
    if not session:
        return JsonResponse({'status':'error','detail':'Sesión no encontrada o ya cerrada.'}, status=404)

    if not request.user.is_superuser:
        if session.teacher_id != teacher.id:
            return JsonResponse({'status':'error','detail':'No eres el docente de esta sesión.'}, status=403)

    # Completar FALTOS
    presentes_ids = set(session.records.values_list('student_id', flat=True))
    for st in session.course.students.all():
        if st.id not in presentes_ids:
            AttendanceSessionRecord.objects.get_or_create(session=session, student=st, defaults={'status': 'FALTO'})
            AttendanceRecord.objects.get_or_create(
                student=st, date=session.date, course=session.course,
                defaults={'time': timezone.localtime().time(), 'status': 'FALTO'}
            )

    session.is_active = False
    session.end_time = timezone.localtime().time()
    session.save(update_fields=['is_active','end_time'])
    return JsonResponse({'status': 'ok'})


# ---------- LISTA / DETALLE (plantilla correcta y soporte a superuser) ----------
@login_required
def session_list_view(request):
    """
    - Superuser ve todas las sesiones y todos los cursos.
    - Docente ve solo sus sesiones y sus cursos.
    Renderiza: attendance_app/session_list.html
    """
    # sesiones
    if request.user.is_superuser:
        sessions = AttendanceSession.objects.all().order_by('-date', '-start_time')
    else:
        teacher = getattr(request.user, 'teacher_profile', None)
        sessions = AttendanceSession.objects.none() if teacher is None else \
                   AttendanceSession.objects.filter(teacher=teacher).order_by('-date', '-start_time')

    # cursos para autocompletar el filtro: si es superuser -> todos, sino -> cursos del docente
    if request.user.is_superuser:
        courses = Course.objects.all().order_by('name')
    else:
        teacher = getattr(request.user, 'teacher_profile', None)
        courses = Course.objects.filter(teacher=teacher).order_by('name') if teacher else Course.objects.none()

    return render(request, 'attendance_app/session_list.html', {
        'sessions': sessions,
        'courses': courses
    })



@login_required
def session_detail_view(request, session_id):
    """
    - Superuser puede ver cualquiera.
    - Docente solo las suyas.
    """
    session = get_object_or_404(AttendanceSession, id=session_id)
    if (not request.user.is_superuser) and (getattr(request.user, 'teacher_profile', None) != session.teacher):
        return HttpResponseBadRequest('No tienes permiso para ver esta sesión.')

    # registros de sesión (lo que ya tenías)
    records = session.records.select_related('student').order_by('student__last_name')

    # ---> Nuevo: buscar la hora (AttendanceRecord) por cada estudiante para esta sesión (fecha + curso)
    # Hacemos una única query para eficiencia:
    from django.db.models import Q
    ar_qs = AttendanceRecord.objects.filter(date=session.date, course=session.course).only('student_id', 'time')
    # construir mapping student_id -> hora_formateada (o '-' si no hay)
    attendance_time_by_student = {}
    for ar in ar_qs:
        if ar.time:
            attendance_time_by_student[ar.student_id] = ar.time.strftime('%H:%M')
        else:
            attendance_time_by_student[ar.student_id] = '-'

    # Preparamos una lista de pares (session_record, time_str) para usar directamente en template
    records_with_time = []
    for r in records:
        t = attendance_time_by_student.get(r.student_id, '-')
        records_with_time.append({
            'record': r,
            'time': t
        })

    return render(request, 'attendance_app/session_detail.html', {
        'session': session,
        # sustituimos 'records' por 'records_with_time' (puedes mantener ambos si quieres compatibilidad)
        'records_with_time': records_with_time,
        # mantener 'records' por compatibilidad si otros lugares lo usan
        'records': records,
    })

# ----------------- IP CAM -----------------

def _probe_snapshot_url():
    auth = HTTPBasicAuth(settings.IPCAM_USER, settings.IPCAM_PASS)
    for url in settings.IPCAM_SNAPSHOT_CANDIDATES:
        try:
            r = requests.get(url, auth=auth, timeout=4)
            if r.status_code == 200 and r.headers.get("Content-Type","").lower().startswith("image"):
                return url
        except Exception:
            pass
    return None

def ipcam_snapshot(request):
    url = _probe_snapshot_url()
    if not url:
        return HttpResponse("No hay snapshot válido", status=502)
    auth = HTTPBasicAuth(settings.IPCAM_USER, settings.IPCAM_PASS)
    r = requests.get(url, auth=auth, timeout=5)
    if r.status_code != 200:
        return HttpResponse("Snapshot falló", status=502)
    return HttpResponse(r.content, content_type="image/jpeg")

def _snapshot_mjpeg_generator():
    fps = getattr(settings, "IPCAM_SNAPSHOT_FPS", 6)
    interval = 1.0 / max(1, fps)
    url = _probe_snapshot_url()
    if not url:
        yield b''; return
    auth = HTTPBasicAuth(settings.IPCAM_USER, settings.IPCAM_PASS)
    import time as _t
    while True:
        t0 = _t.time()
        try:
            r = requests.get(url, auth=auth, timeout=5)
            if r.status_code == 200 and r.content:
                jpg = r.content
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n'
                       b'Content-Length: ' + str(len(jpg)).encode() + b'\r\n\r\n' +
                       jpg + b'\r\n')
        except Exception:
            _t.sleep(0.5)
        dt = _t.time() - t0
        if dt < interval:
            _t.sleep(interval - dt)

def ipcam_stream(request):
    return StreamingHttpResponse(
        _snapshot_mjpeg_generator(),
        content_type='multipart/x-mixed-replace; boundary=frame'
    )

# --- Flexible IP cam helpers (add to views.py) ---
import urllib.parse
from requests.exceptions import RequestException

def _probe_snapshot_url_from_param(url_param):
    """
    Recibe: url_param que puede ser:
      - una URL completa (http/https/mjpeg/rtsp proxied via camera device that returns JPEG)
      - o vacío -> fallback a settings list (compatibilidad)
    Devuelve la primera URL válida (la misma que se probea).
    """
    auth = HTTPBasicAuth(settings.IPCAM_USER, settings.IPCAM_PASS) if getattr(settings, "IPCAM_USER", "") else None

    candidates = []
    if url_param:
        # url_param posiblemente venga codificada en base64 o en raw; tratamos como raw URL
        try:
            u = urllib.parse.unquote(url_param)
            candidates.append(u)
        except Exception:
            candidates.append(url_param)
    # fallback a settings
    candidates.extend(getattr(settings, "IPCAM_SNAPSHOT_CANDIDATES", []) or [])

    for url in candidates:
        try:
            # small timeout; la mayoría de cámaras HTTP/JPEG responden con image/*
            r = requests.get(url, auth=auth, timeout=4, stream=True)
            if r.status_code == 200:
                ctype = r.headers.get("Content-Type","").lower()
                if ctype.startswith("image") or 'jpeg' in ctype or 'jpg' in ctype:
                    return url
                # some RTSP won't respond via HTTP; still return candidate (caller manejará fallo)
                return url
        except RequestException:
            continue
    return None

def ipcam_snapshot(request):
    """
    GET param: ?url=<url_encoded>  (optional)
    Si no hay url, usa IPCAM_SNAPSHOT_CANDIDATES en settings (compatibilidad).
    """
    url_param = request.GET.get('url')
    url = _probe_snapshot_url_from_param(url_param)
    if not url:
        return HttpResponse("No hay snapshot válido", status=502)
    auth = HTTPBasicAuth(settings.IPCAM_USER, settings.IPCAM_PASS) if getattr(settings, "IPCAM_USER", "") else None
    try:
        r = requests.get(url, auth=auth, timeout=6, stream=True)
        if r.status_code != 200 or not r.content:
            return HttpResponse("Snapshot falló", status=502)
        return HttpResponse(r.content, content_type="image/jpeg")
    except RequestException:
        return HttpResponse("Snapshot error", status=502)

def ipcam_stream(request):
    """
    Sirve MJPEG a partir de una URL candidata.
    Acepta ?url=<url_encoded> si quieres apuntar a una cámara concreta.
    """
    url_param = request.GET.get('url')
    url = _probe_snapshot_url_from_param(url_param)
    if not url:
        return HttpResponse("No hay fuente válida", status=502)

    auth = HTTPBasicAuth(settings.IPCAM_USER, settings.IPCAM_PASS) if getattr(settings, "IPCAM_USER", "") else None
    fps = getattr(settings, "IPCAM_RTSP_FPS", 6)
    interval = 1.0 / max(1, fps)

    def _generator():
        import time as _t
        while True:
            t0 = _t.time()
            try:
                r = requests.get(url, auth=auth, timeout=5)
                if r.status_code == 200 and r.content:
                    jpg = r.content
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n'
                           b'Content-Length: ' + str(len(jpg)).encode() + b'\r\n\r\n' +
                           jpg + b'\r\n')
            except RequestException:
                _t.sleep(0.5)
            dt = _t.time() - t0
            if dt < interval:
                _t.sleep(interval - dt)

    return StreamingHttpResponse(_generator(),
                                content_type='multipart/x-mixed-replace; boundary=frame')

@csrf_exempt
@login_required
def ipcam_test_api(request):
    """
    POST JSON: { "url": "<url>" }
    Retorna status ok/failed y código HTTP del intento.
    """
    try:
        data = json.loads(request.body or '{}')
        url = data.get('url')
        if not url:
            return JsonResponse({'status':'error','detail':'url required'}, status=400)
        auth = HTTPBasicAuth(settings.IPCAM_USER, settings.IPCAM_PASS) if getattr(settings, "IPCAM_USER", "") else None
        r = requests.get(url, auth=auth, timeout=6, stream=True)
        ok = (r.status_code == 200 and (r.headers.get("Content-Type","").lower().startswith("image") or r.content))
        return JsonResponse({'status':'ok' if ok else 'failed','code': r.status_code})
    except Exception as e:
        return JsonResponse({'status':'error','detail': str(e)}, status=500)
    
# views.py (reemplaza/añade)
import logging, time, urllib.parse
import cv2
from django.http import StreamingHttpResponse, HttpResponse
from django.contrib.auth.decorators import login_required

logger = logging.getLogger(__name__)

@login_required
def ipcam_stream_cv(request):
    """
    Stream MJPEG usando cv2.VideoCapture.
    Accepts ?url=<url_encoded>
    Returns 502 con mensaje si falla (útil para debugging).
    """
    raw = request.GET.get('url') or (getattr(settings, 'IPCAM_SNAPSHOT_CANDIDATES', [None])[0])
    if not raw:
        return HttpResponse("No hay fuente configurada (url missing)", status=502)

    # Si la URL está codificada en URI, decodearla
    url = urllib.parse.unquote(raw)
    logger.info("ipcam_stream_cv: trying URL=%s", url)

    # Intento abrir VideoCapture
    cap = cv2.VideoCapture(url)
    if not cap or not cap.isOpened():
        logger.error("ipcam_stream_cv: cannot open VideoCapture for URL=%s", url)
        return HttpResponse(f"Cannot open camera URL via OpenCV: {url}", status=502)

    fps = getattr(settings, "IPCAM_RTSP_FPS", 6)
    quality = getattr(settings, "IPCAM_RTSP_JPEG_QUALITY", 65)
    target_w = getattr(settings, "IPCAM_RTSP_TARGET_WIDTH", None)
    target_h = getattr(settings, "IPCAM_RTSP_TARGET_HEIGHT", None)

    def gen():
        try:
            while True:
                ret, frame = cap.read()
                if not ret or frame is None:
                    logger.warning("ipcam_stream_cv: frame read failed (ret=%s). Reattempting...", ret)
                    # intentar un pequeño reconectar
                    time.sleep(0.5)
                    continue
                if target_w and target_h:
                    try:
                        frame = cv2.resize(frame, (int(target_w), int(target_h)))
                    except Exception:
                        pass
                ok, jpg = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
                if not ok:
                    logger.warning("ipcam_stream_cv: imencode failed, skipping frame.")
                    continue
                jpg_bytes = jpg.tobytes()
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n'
                       b'Content-Length: ' + str(len(jpg_bytes)).encode() + b'\r\n\r\n' +
                       jpg_bytes + b'\r\n')
                time.sleep(1.0 / max(1, fps))
        except GeneratorExit:
            logger.info("ipcam_stream_cv: client disconnected")
        except Exception as e:
            logger.exception("ipcam_stream_cv: unexpected error: %s", e)
        finally:
            try:
                cap.release()
            except Exception:
                pass

    return StreamingHttpResponse(gen(), content_type='multipart/x-mixed-replace; boundary=frame')




from django.contrib.auth.decorators import login_required
from django.http import JsonResponse

@login_required
def debug_whoami(request):
    user = request.user
    teacher = getattr(user, 'teacher_profile', None)
    return JsonResponse({
        "username": user.username,
        "is_superuser": user.is_superuser,
        "has_teacher_profile": teacher is not None,
        "teacher_id": getattr(teacher, "id", None),
        "courses_of_teacher": list(
            teacher.courses.values("id","name") if teacher else []
        ),
    })

#clase 14/11/2025
# views.py (añadir imports si no los tienes al inicio)
from django.utils import timezone
from datetime import timedelta
from django.db.models import Count, Q
from collections import OrderedDict

@login_required
def dashboard_trends_view(request):
    teacher = request.user.teacher_profile
    today = timezone.localdate()
    start = today - timedelta(days=6)   # últimos 7 días: start .. today

    # cursos del docente ordenados
    cursos = list(Course.objects.filter(teacher=teacher).order_by('name').values('id','name'))
    curso_ids = [c['id'] for c in cursos]

    # estudiantes por curso (dict curso_id -> count)
    students_count_qs = Course.objects.filter(id__in=curso_ids).annotate(nstudents=Count('students'))
    students_by_course = {c.id: c.nstudents for c in students_count_qs}

    # AttendanceRecord en rango (filtramos por fecha y cursos del teacher)
    ar_qs = AttendanceRecord.objects.filter(course__in=curso_ids, date__range=(start, today), status='PRESENTE')

    # 1) tendencia por curso: total presentes en 7 días por curso
    presents_by_course = dict(ar_qs.values_list('course_id').annotate(total=Count('id')).values_list('course_id','total'))
    # normalize to percentage: percent = total / (students_count * days) * 100
    # We'll compute days_with_sessions_by_course (optional) — simpler: use 7 days
    days = 7
    trend_labels = []
    trend_values = []
    trend_tooltips = []
    for c in cursos:
        cid = c['id']
        total_present = presents_by_course.get(cid, 0)
        students_n = students_by_course.get(cid, 0) or 1
        possible = students_n * days
        percent = round((total_present / possible) * 100, 1) if possible else 0
        trend_labels.append(c['name'])
        trend_values.append(percent)
        trend_tooltips.append({'present': total_present, 'possible': possible, 'percent': percent})

    # 2) heatmap: matrix courses x days with % per day
    # build ordered list of days strings
    fechas = [start + timedelta(days=i) for i in range(7)]
    fechas_str = [d.strftime('%Y-%m-%d') for d in fechas]
    # compute presents by (course_id, date)
    ar_by_course_date = {}
    ar_by_course_date_qs = ar_qs.values('course_id','date').annotate(total=Count('id'))
    for row in ar_by_course_date_qs:
        key = (row['course_id'], row['date'].strftime('%Y-%m-%d'))
        ar_by_course_date[key] = row['total']

    # build heatmap matrix (percentages and tooltips)
    heat_labels = [c['name'] for c in cursos]
    heat_data = []      # array of arrays (rows per course)
    heat_tooltips = []  # parallel
    for c in cursos:
        row = []
        row_tool = []
        cid = c['id']
        students_n = students_by_course.get(cid, 0) or 1
        for f in fechas_str:
            presents = ar_by_course_date.get((cid, f), 0)
            pct = round((presents / students_n) * 100, 1) if students_n else 0
            row.append(pct)
            row_tool.append({'date': f, 'present': presents, 'students': students_n, 'percent': pct})
        heat_data.append(row)
        heat_tooltips.append(row_tool)

    # 3) ranking estudiantes más constantes — por defecto el primer curso si existe
    selected_course_id = int(request.GET.get('course_id') or (curso_ids[0] if curso_ids else 0))
    # periodo para consistencia: últimos 30 días (puedes cambiar)
    start_30 = today - timedelta(days=29)
    # sessions count for course in period (use AttendanceSession.date)
    sessions_count = AttendanceSession.objects.filter(course_id=selected_course_id, date__range=(start_30, today)).count()
    # attendance per student in that course in period
    student_att_qs = AttendanceRecord.objects.filter(
        course_id=selected_course_id,
        date__range=(start_30, today),
        status='PRESENTE'
    ).values('student_id').annotate(days_present=Count('id')).order_by('-days_present')[:8]

    top_students = []
    for s in student_att_qs:
        student_obj = Student.objects.filter(id=s['student_id']).first()
        pct = round((s['days_present'] / sessions_count) * 100, 1) if sessions_count else 0
        top_students.append({
            'id': s['student_id'],
            'name': str(student_obj) if student_obj else '',
            'days_present': s['days_present'],
            'percent': pct
        })

    context = {
        'cursos': cursos,
        'trend_labels': trend_labels,
        'trend_values': trend_values,
        'trend_tooltips': trend_tooltips,
        'heat_labels': heat_labels,
        'heat_dates': [d.strftime('%d/%m') for d in fechas],  # short labels for columns
        'heat_data': heat_data,
        'heat_tooltips': heat_tooltips,
        'selected_course_id': selected_course_id,
        'top_students': top_students,
        'sessions_count': sessions_count,
    }
    # añade tus variables ya existentes (ej: dias_json, asistencias_json) si las necesitas
    return render(request, 'attendance_app/dashboard_trends_partial.html', context)


@login_required
def dashboard_asistencias_view(request):
    """
    Página: Asistencias de hoy — vista por curso.
    Para cada curso del docente devuelve:
      - nombre, id
      - present_count, faltas_count
      - last_mark_time (si existe)
      - lista de estudiantes con {id, name, photo_url, status, time}
    """
    teacher = request.user.teacher_profile
    hoy = timezone.localdate()

    # cursos del docente
    cursos = list(Course.objects.filter(teacher=teacher).order_by('name'))

    # AttendanceRecord para todos los cursos del teacher hoy (una sola query)
    ar_qs = AttendanceRecord.objects.filter(course__in=cursos, date=hoy).select_related('student', 'course')

    # mapping (course_id, student_id) -> AttendanceRecord
    ar_map = {}
    for ar in ar_qs:
        ar_map[(ar.course_id, ar.student_id)] = ar

    courses_attendance = []
    for c in cursos:
        students = list(c.students.all().order_by('last_name', 'first_name'))
        present_count = 0
        last_time = None

        students_list = []
        for s in students:
            rec = ar_map.get((c.id, s.id))
            status = rec.status if rec else 'FALTO'
            time_str = rec.time.strftime('%H:%M:%S') if (rec and rec.time) else None
            if status == 'PRESENTE':
                present_count += 1
                # compute last_time per course
                if rec and rec.time:
                    if (not last_time) or (rec.time > last_time):
                        last_time = rec.time
            students_list.append({
                'id': s.id,
                'name': str(s),
                'photo_url': (s.photo.url if getattr(s, 'photo', None) else None),
                'status': status,
                'time': time_str
            })

        total_students = len(students)
        faltas_count = (total_students - present_count) if total_students >= 0 else 0
        last_time_str = last_time.strftime('%H:%M:%S') if last_time else None

        courses_attendance.append({
            'id': c.id,
            'name': c.name,
            'classroom': (c.classroom.name if getattr(c, 'classroom', None) else ''),
            'present_count': present_count,
            'faltas_count': faltas_count,
            'total_students': total_students,
            'last_mark': last_time_str,
            'students': students_list,
        })

    # contexto: mantenemos compatibilidad con otras variables si las necesitases
    context = {
        'teacher': teacher,
        'courses_attendance': courses_attendance,
        'hoy': hoy,
    }

    return render(request, 'attendance_app/dashboard_asistencias.html', context)

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q

@login_required
def dashboard_faltas_view(request):
    """
    Dashboard: faltas del día para los cursos del docente.
    - lista 'faltas' con estudiantes que no tienen AttendanceRecord hoy (en cursos del docente)
    - 'courses_most_absences' : cursos ordenados por # faltas hoy (desc)
    - 'hoy' devuelto para mostrar en template
    """
    teacher = getattr(request.user, 'teacher_profile', None)
    if teacher is None and not request.user.is_superuser:
        return HttpResponseBadRequest("Usuario no autorizado")

    # cursos del docente
    cursos = Course.objects.filter(teacher=teacher) if not request.user.is_superuser else Course.objects.all()

    hoy = timezone.localdate()

    # estudiantes del docente (únicos)
    estudiantes = Student.objects.filter(courses__in=cursos).distinct()

    # lista de estudiantes que faltaron HOY (no hay AttendanceRecord para date=hoy y course en cursos)
    faltas = [e for e in estudiantes if not AttendanceRecord.objects.filter(student=e, date=hoy, course__in=cursos).exists()]

    # Cursos ordenados por número de faltas hoy (anotación eficiente usando related_name 'attendances')
    courses_most_absences = cursos.annotate(
        faltas_today=Count('attendances', filter=Q(attendances__date=hoy, attendances__status='FALTO'))
    ).order_by('-faltas_today')

    context = {
        'hoy': hoy,
        'cursos': cursos,
        'faltas': faltas,
        'courses_most_absences': courses_most_absences,
        'total_faltas': len(faltas),
    }
    return render(request, 'attendance_app/dashboard_faltas.html', context)


#AÑADIDO EL 20/11/2025
