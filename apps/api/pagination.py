"""Page-number pagination: 50 per page by default, at most 200 (SPEC.md §9)."""

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200
