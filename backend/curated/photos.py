"""The photo chosen by eye for each place that leads a ready-made quest.

Left alone, the site shows the first photo Google has of a place, and that can
be anything: one was the club's own advert. These places open the home page, so
theirs were looked at and chosen.

Google lets us keep a place's id, but not the name of a photo ("You cannot
cache a photo name", developers.google.com/maps/documentation/places/web-service/place-photos).
So a choice is written down as a mark worked out from the photo: `photo_mark` in
`services/place_photo_service.py`. To see a place's photos with their marks,
free of charge:

    python -m scripts.place_photos <place id>

The best comes first. When Google no longer lists any of them, the place is
back to Google's first photo; the same command without an id says which.
"""

CHOSEN_PHOTOS: dict[str, tuple[str, ...]] = {
    # Hyderabad
    "ChIJm5MaboqXyzsR-xPxquRpWss": ("b11604d01c6b",),  # Charminar, at dusk
    "ChIJBdTHClGRyzsRjU5SWqXEeJk": ("053d726c34f9",),  # Olive: its terrace
    "ChIJu9dj4oeXyzsRQaBpm0uTOzU": ("7b2e765a4beb",),  # Salar Jung Museum: the white front
    "ChIJj9g7iFeRyzsRbTszJRXfmk8": ("c0f0ecf70d55",),  # Smaaash: the arcade, lit up
    "ChIJpeyxLF-XyzsRXBhk5vcfEmU": ("b82455d7944b",),  # Lumbini Park: the lit waterfall at night
    "ChIJo4s60UmRyzsRKYZvlISkk3s": ("8ab0b0df08b7",),  # Mystery Rooms: the way in
    "ChIJWUl-wiqXyzsRud1hDiZM0aM": ("eca9aff1fd6c",),  # Roastery: the courtyard
    "ChIJEadvQpeWyzsR9dHNyw6hS4A": ("8e35b9d19a6d",),  # Qutub Shahi Tombs
    # Bangalore
    "ChIJHdPykcEVrjsRIr4v35kLEY4": ("03b3f53d339b",),  # Lalbagh: flower beds and the Glass House
    "ChIJq6qa730WrjsRuZg7TTRYPow": ("9f32f756523d",),  # Blossom: a shelf of comics
    "ChIJqZQybIEWrjsRezNLL4Ju2Gk": ("f53f620a530e",),  # National Gallery of Modern Art: the mansion
    "ChIJGe0PTrsWrjsRwiOUSdxHiq0": ("a4f2a48b9130",),  # Chinita: tables by the window
    "ChIJdz4L2VEUrjsRvSsPGCwDl2I": ("7a26106ece68",),  # Truffles: a burger
    "ChIJzVAUlTIWrjsRJgrhXgyf-Gs": ("046cbdd36849",),  # Sankey Tank: the water
    "ChIJL2fQ53MWrjsRuN9D6aalLMY": ("c0345956aea4",),  # Cubbon Park: the path to the bandstand
    "ChIJmwJpvowVrjsR0JVGQxxLHms": ("bf985e691b81",),  # Bugle Rock: the steps under the trees
    # Gurgaon
    "ChIJPdvhrs0ZDTkRJQws-tJOEKw": ("873fa22809e0",),  # Comorin: tables outside at night
    "ChIJbVcEG0wZDTkR1YJDC2d-Ijs": ("b651c53baf2b",),  # ISKATE: the rink
    "ChIJj74XKwAhDTkRI1gPbtkwWWw": ("676501037ac4",),  # Potters' Hub: the studio
    "ChIJ0WNzy-IYDTkRmSJmV7yXnPw": ("d36c7465ed4a",),  # Roots: under the thatch
    "ChIJIbYc908YDTkRT6nYkAzAAzc": ("25d505bab04c",),  # Cocktails and Dreams: the bar
    "ChIJT3qGkQgZDTkR-eyLhGnwK_Q": ("a184d6b20d9b",),  # Mystery Rooms: the lobby
    # Ultrex: the courts, else its front at night. Google's first is the advert.
    "ChIJTd2Q2kUZDTkRNh1SXWzVGoo": ("8e4cdc26a303", "668986fb5ac0"),
    "ChIJ8beaD9YfDTkRLQF3QzM6QyY": ("bfd97da8fa94",),  # Aravali Biodiversity Park: the forest
    "ChIJrWQPWEXnDDkR9Qs0C1tJd_4": ("624826b5fd3d",),  # SkyJumper: the trampolines
}
