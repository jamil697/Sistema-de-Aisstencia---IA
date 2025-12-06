from django.urls import path
from django.contrib.auth import views as auth_views
from . import views
from .views import redirect_after_login_view, ipcam_stream, ipcam_snapshot

urlpatterns = [
    path('', auth_views.LoginView.as_view(template_name='attendance_app/login.html'), name='login'),
    path('dashboard/', views.dashboard_view, name='dashboard'),

    # Cámara
    path('camera/<int:course_id>/', views.camera_page, name='camera_course'),

    # Selección de curso
    path('select-course/', views.select_course_view, name='select_course'),

    # API reconocimiento / estado / marcar
    path('api/recognize/', views.recognize_view, name='recognize_view'),
    path('api/status/<int:course_id>/', views.attendance_status_api, name='attendance_status_api'),
    path('api/mark/', views.mark_attendance_api, name='mark_attendance_api'),

    # Exportar CSV
    path('export/csv/<int:course_id>/', views.export_csv, name='export_csv_by_course'),

    # Login / Logout
    path('login/', auth_views.LoginView.as_view(template_name='attendance_app/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),

    # Redirección luego de login
    path('redirect-after-login/', redirect_after_login_view, name='redirect_after_login'),

    # Páginas dashboard
    path('dashboard/cursos/', views.dashboard_cursos_view, name='dashboard_cursos'),
    path('dashboard/estudiantes/', views.dashboard_estudiantes_view, name='dashboard_estudiantes'),
    path('dashboard/asistencias/', views.dashboard_asistencias_view, name='dashboard_asistencias'),
    path('dashboard/faltas/', views.dashboard_faltas_view, name='dashboard_faltas'),

    # Sesiones (lista/detalle) + APIs usadas por camera.html
    path('sessions/', views.session_list_view, name='session_list'),
    path('sessions/<int:session_id>/', views.session_detail_view, name='session_detail'),
    path('api/start-session/', views.start_session, name='start_session'),
    path('api/stop-session/', views.stop_session, name='stop_session'),

    # IP cam
    path('ipcam/stream/', ipcam_stream, name='ipcam_stream'),
    path('ipcam/snapshot/', ipcam_snapshot, name='ipcam_snapshot'),
    # urls.py (añadir)
    path('api/ipcam-test/', views.ipcam_test_api, name='ipcam_test_api'),
    path('ipcam/stream-cv/', views.ipcam_stream_cv, name='ipcam_stream_cv'),


    path('api/debug/whoami/', views.debug_whoami, name='debug_whoami'),

]
