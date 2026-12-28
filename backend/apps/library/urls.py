from django.urls import path

from . import views

urlpatterns = [
    path("books", views.Books.as_view()),
    path("search", views.LibrarySearch.as_view()),
    path("books/<uuid:book_id>", views.BookView.as_view()),
    path("books/<uuid:book_id>/chapters/<int:chapter_id>", views.ChapterView.as_view()),
    path("books/<uuid:book_id>/content", views.Content.as_view()),
    path("books/<uuid:book_id>/cover", views.Cover.as_view()),
    path("books/<uuid:book_id>/figures/<str:name>", views.Figure.as_view()),
    path("books/<uuid:book_id>/original", views.OriginalFile.as_view()),
    path("books/<uuid:book_id>/epub", views.ExportEpub.as_view()),
    path("books/<uuid:book_id>/search", views.BookSearch.as_view()),
    path("local-files/<str:token>", views.local_file),
]
