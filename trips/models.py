from django.db import models


class Place(models.Model):
    """A US city, town or community. Used to find the start, the finish and the stations."""

    key = models.CharField(max_length=100)  # the name reduced by places.name_key()
    name = models.CharField(max_length=100)
    county = models.CharField(max_length=60)
    state = models.CharField(max_length=2)
    lat = models.FloatField()
    lon = models.FloatField()
    official = models.BooleanField()  # a Census place, not only a named neighbourhood or hamlet
    population = models.PositiveIntegerField(default=0)  # 0 when the Census has no figure

    class Meta:
        indexes = (models.Index(fields=["key", "state"]),)

    def __str__(self) -> str:
        return f"{self.name}, {self.state}"


class FuelStation(models.Model):
    """One truck stop from the price file. Its position is that of its city, not its address."""

    opis_id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    price = models.FloatField()  # dollars per gallon
    lat = models.FloatField()
    lon = models.FloatField()

    def __str__(self) -> str:
        return f"{self.name}, {self.city}, {self.state}"
