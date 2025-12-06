from django.contrib import admin
from .models import Student, AttendanceRecord, Teacher, Course, Classroom, StudentImage 
from django.utils.html import format_html

admin.site.register(AttendanceRecord)
admin.site.register(Teacher)
admin.site.register(Course)
admin.site.register(Classroom)

class StudentImageInline(admin.TabularInline):  # o StackedInline
    model = StudentImage
    extra = 3  # cuántas filas vacías muestra por defecto
    fields = ('preview', 'image', )
    readonly_fields = ('preview', )

    def preview(self, obj):
        if obj and obj.image:
            return format_html('<img src="{}" style="height:80px; border-radius:6px;" />', obj.image.url)
        return "-"

@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ('first_name', 'last_name', 'student_id')
    search_fields = ('first_name', 'last_name', 'student_id')
    inlines = [StudentImageInline]

# Si quieres ver StudentImage también como lista independiente:
@admin.register(StudentImage)
class StudentImageAdmin(admin.ModelAdmin):
    list_display = ('student', 'image', 'created_at')
    search_fields = ('student__first_name', 'student__last_name', 'student__student_id')

