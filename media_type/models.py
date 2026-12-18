from django.db import models


class MediaType(models.Model):
    """The kind of content: Text, Image or Video.

    Used for a post's main format and for each file attached to a post.
    """

    name = models.CharField(max_length=50, unique=True)
    code = models.SlugField(max_length=20, unique=True, help_text="Stable id used by code, e.g. text, image, video.")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
