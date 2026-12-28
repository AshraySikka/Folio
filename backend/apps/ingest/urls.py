from django.urls import path

from . import views

urlpatterns = [
    path("uploads", views.StartUpload.as_view()),
    path("books/<uuid:book_id>/uploaded", views.FinishUpload.as_view()),
    path("books/<uuid:book_id>/job", views.BookJob.as_view()),
    path("books/<uuid:book_id>/reprocess", views.Reprocess.as_view()),
]
