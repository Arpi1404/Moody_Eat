"""Gurgaon — nine hand-authored quests against real venues.

Three date, four friends, one solo, one family; no venue appears twice. Place
names, addresses and coordinates are accurate, ratings and review counts
reflect each venue's Google Maps profile at the time of writing, and every
provider_id is a real Google Place ID (checked by scripts/verify_curated.py).

A quest that does not work every day of the week says so in `closed_days`.
"""

import uuid
from datetime import time

from curated.builders import CREATED_AT, place, stop
from models import ClosedDay, CostEstimate, Occasion, Quest, StopCategory, TravelMode

QUESTS: list[Quest] = [
    # ── DATE ──
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000012"),
        title="Golf Course Road, Dressed Up",
        audience_line="For the night you both agreed to make an effort.",
        occasion=Occasion.date,
        total_duration_minutes=240,
        total_cost_estimate=CostEstimate.splurge,
        narrative=(
            "The night you both agreed to make an effort. Start slow at Quill and Canvas in South "
            "Point Mall — a bookshop with an art gallery attached, and the quickest way to find "
            "out what the other person actually likes. Then cross Golf Course Road to Two Horizon "
            "Center for dinner at Comorin: regional Indian comfort food from the people behind "
            "Indian Accent, with a fraction of the ceremony. Whisky Samba is a few doors down for "
            "the nightcap, so the car stays parked until you leave."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJO4lOY9wYDTkR1eNa4RQG2E8",
                    "Quill and Canvas",
                    "South Point Mall, Golf Course Road, DLF Phase 5, Gurugram 122011",
                    28.4483,
                    77.0993,
                    4.9,
                    ["book_store", "art_gallery"],
                    user_ratings_total=269,
                ),
                StopCategory.activity,
                time(18, 15),
                time(19, 0),
                "Books and a gallery under one roof, open till 8:30 — half an hour of browsing tells you more about a person than an hour of small talk over a menu.",
                travel_to_next_minutes=7,
            ),
            stop(
                place(
                    "ChIJPdvhrs0ZDTkRJQws-tJOEKw",
                    "Comorin",
                    "First Floor, Two Horizon Center, Golf Course Road, DLF Phase 5, Gurugram 122009",
                    28.4513,
                    77.0967,
                    4.5,
                    ["indian_restaurant", "restaurant"],
                    user_ratings_total=3850,
                ),
                StopCategory.restaurant,
                time(19, 7),
                time(20, 50),
                "Order across the menu and share: the Champaran meat with sattu paratha, then the cheeni malai toast for dessert. The bar here is serious too, so don't save all your drinking for next door.",
                travel_to_next_minutes=2,
                travel_mode=TravelMode.walking,
            ),
            stop(
                place(
                    "ChIJbTc5i7UYDTkRSEKSd63it4U",
                    "Whisky Samba",
                    "Two Horizon Center, Golf Course Road, DLF Phase 5, Gurugram 122009",
                    28.4514,
                    77.0969,
                    4.3,
                    ["cocktail_bar", "bar_and_grill"],
                    user_ratings_total=4649,
                ),
                StopCategory.bar,
                time(20, 52),
                time(22, 15),
                "One of the longest whisky lists in the city and open till 2 AM. Tell the bartender what you usually drink and let them choose — it beats pretending to know the menu.",
            ),
        ],
    ),
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000023"),
        title="On Ice, Then Lunch",
        audience_line="For a daytime date that would rather wobble before it sits.",
        occasion=Occasion.date,
        total_duration_minutes=165,
        total_cost_estimate=CostEstimate.splurge,
        narrative=(
            "A daytime date with the skating first and lunch after. Be at ISKATE, on the sixth floor of "
            "Ambience Mall, as it opens at noon, and get on the ice before lunch. Whoever finds their "
            "feet first does the steadying. Then drive to Burma Burma in DLF CyberHub for a long lunch "
            "of samosa soup, tea leaf salad and khow suey. It is vegetarian and pours no alcohol. The "
            "Big Chill's dessert counter is a three-minute walk on from Burma Burma if you want "
            "something sweet."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJbVcEG0wZDTkR1YJDC2d-Ijs",
                    "ISKATE by Roseate",
                    "6th Floor, Ambience Mall, NH 48, Gurugram 122010",
                    28.5033,
                    77.0975,
                    4.4,
                    ["ice_skating_rink"],
                    user_ratings_total=4501,
                ),
                StopCategory.activity,
                time(12, 0),
                time(13, 5),
                "An indoor rink, so the weather doesn't come into it. Skating is sold in time slots: book the first you can, and bring a warm layer, because a rink is a cold room. Hold the rail as long as you like.",
                travel_to_next_minutes=15,
            ),
            stop(
                place(
                    "ChIJF6QrXDgZDTkRXOymqHJU35o",
                    "Burma Burma Restaurant & Tea Room",
                    "Ground Floor, DLF CyberHub, DLF Cyber City, Gurugram 122002",
                    28.4946,
                    77.0885,
                    4.6,
                    ["burmese_restaurant", "tea_house", "restaurant"],
                    user_ratings_total=3782,
                ),
                StopCategory.restaurant,
                time(13, 20),
                time(14, 45),
                "Nothing like the menus around it: samosa soup, tea leaf salad, khow suey, and a tea list worth reading. Lunch runs 12 to 3:30pm on weekdays and to 4pm at weekends, and tables go fast, so book.",
            ),
        ],
    ),
    # No sessions on Mondays. The studio itself is open on Mondays on Google, so
    # `closed_days` (which the hours check compares with Google) has nothing to
    # declare; the stop note says it instead. Session days and times are from
    # the studio's booking page on District, read on 12 Dec 2026.
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000024"),
        title="Pottery for Two",
        audience_line="For a daytime date with something to do with your hands.",
        occasion=Occasion.date,
        total_duration_minutes=210,
        total_cost_estimate=CostEstimate.splurge,
        narrative=(
            "A daytime date with something to make before you eat. Book two seats in the 11am "
            "session at Potters' Hub in Sector 59. You shape clay by hand, with a teacher "
            "guiding you, until about 12:45. Sessions run Tuesday to Sunday and they are small, "
            "so book before you plan the day. Spezia Bistro is close by at Magnum Global Park, "
            "five minutes by car or about ten on foot, for pizza and pasta. From Tuesday to "
            "Saturday there is a 2pm session too, if you would rather have lunch first."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJj74XKwAhDTkRI1gPbtkwWWw",
                    "Potters' Hub",
                    "Ascott Ireo City Central, Gate No. 2, Sector 59, Gurugram 122098",
                    28.4081,
                    77.1037,
                    4.9,
                    ["art_studio"],
                    user_ratings_total=123,
                ),
                StopCategory.activity,
                time(11, 0),
                time(12, 45),
                "At Gate 2 of Ireo City Central (unit UG-60). The guided session is hand-building: pinch, coil and slab. Clay, tools and tea are included; glazing and firing cost extra. Book on the District app or with the studio. No sessions on Mondays.",
                travel_to_next_minutes=5,
            ),
            stop(
                place(
                    "ChIJRUOwQQAhDTkR5jXzhcaSQlA",
                    "Spezia Bistro",
                    "Ground Floor, Magnum Global Park Tower 2, Sector 58, Gurugram 122098",
                    28.4109,
                    77.1076,
                    4.8,
                    ["restaurant"],
                    user_ratings_total=636,
                ),
                StopCategory.restaurant,
                time(13, 0),
                time(14, 30),
                "A branch of Delhi's Spezia Bistro on the ground floor of Magnum Global Park, five minutes from the studio and open noon to 11pm every day. Italian first (pizza and pasta), with sushi and other Asian dishes on the same menu. Tables can be booked on Zomato.",
            ),
        ],
    ),
    # ── FRIENDS ──
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000013"),
        title="Sector 29, Two Breweries Deep",
        audience_line="For beer drinkers who want the whole night on foot.",
        occasion=Occasion.friends,
        total_duration_minutes=300,
        total_cost_estimate=CostEstimate.mid,
        narrative=(
            "Sector 29 is Gurgaon's brewery strip, and the names on it change faster than anyone "
            "can keep up with — these two haven't needed to. Line your stomach first at Roots, "
            "the cafe in the park on the edge of Leisure Valley, because nobody makes good "
            "decisions on an empty one. Then Downtown for the first round of fresh beer and a "
            "proper dinner, and Open Tap a few doors along for the comparison round. The whole "
            "night is on foot, which matters by the third pint."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJ0WNzy-IYDTkRmSJmV7yXnPw",
                    "Roots - Cafe in the Park",
                    "Leisure Valley Road, near Rajiv Gandhi Park, Sector 29, Gurugram 122009",
                    28.4695,
                    77.0683,
                    4.3,
                    ["cafe", "breakfast_restaurant", "coffee_shop"],
                    user_ratings_total=6206,
                ),
                StopCategory.cafe,
                time(17, 30),
                time(18, 30),
                "Outdoor tables under the trees and a kitchen that shuts at nine. Chai and a plate of something here is the cheapest insurance you'll buy all night.",
                travel_to_next_minutes=8,
                travel_mode=TravelMode.walking,
            ),
            stop(
                place(
                    "ChIJ-yw62ZgZDTkRU2-mfRo2OGc",
                    "Downtown Diner & Fresh Beer Cafe",
                    "34, Leisure Valley Road, Sector 29, Gurugram 122009",
                    28.4681,
                    77.0630,
                    4.5,
                    ["brewery", "brewpub", "pub"],
                    user_ratings_total=10994,
                ),
                StopCategory.bar,
                time(18, 38),
                time(20, 30),
                "One of the best-rated breweries on the strip, and it has stayed that way while neighbours opened and closed. Get a sampler of the house beers for the table, pick a favourite, and eat dinner here rather than at the next stop.",
                travel_to_next_minutes=2,
                travel_mode=TravelMode.walking,
            ),
            stop(
                place(
                    "ChIJg8Bhyv0YDTkRhp9dG7jYfBo",
                    "Open Tap 29",
                    "38, Sector 29, Gurugram 122009",
                    28.4683,
                    77.0634,
                    4.4,
                    ["brewpub", "pub", "brewery"],
                    user_ratings_total=4550,
                ),
                StopCategory.bar,
                time(20, 32),
                time(22, 30),
                "Close enough to Downtown that the walk takes a minute, which is the point: order the same style you just had and argue about which brewery does it better. Open till 2 AM, so nobody has to watch the clock.",
            ),
        ],
    ),
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000014"),
        title="Speakeasy, Pizza, Piano",
        audience_line="For friends who want serious cocktails, then live music.",
        occasion=Occasion.friends,
        total_duration_minutes=285,
        total_cost_estimate=CostEstimate.splurge,
        narrative=(
            "A night with a plot. Start in the Sector 15 market at Cocktails and Dreams "
            "Speakeasy, Yangdup Lama's bar and still the one other Gurgaon bars get measured "
            "against — sit at the counter and let them make what they want to make. Walk ten "
            "minutes to 32nd Avenue, split pizzas at COMO, and be at The Piano Man next door "
            "before the band starts. It's the one room on the strip where people stop talking to "
            "listen."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJIbYc908YDTkRT6nYkAzAAzc",
                    "Cocktails and Dreams Speakeasy",
                    "SCO 23, Sector 15 Part 2 Market, Gurugram 122001",
                    28.4577,
                    77.0444,
                    4.5,
                    ["cocktail_bar", "tibetan_restaurant"],
                    user_ratings_total=2308,
                ),
                StopCategory.bar,
                time(18, 30),
                time(19, 40),
                "One of the city's oldest cocktail bars and still its most serious. Skip the menu, name a spirit and a mood, and order momos to go with whatever arrives.",
                travel_to_next_minutes=10,
                travel_mode=TravelMode.walking,
            ),
            stop(
                place(
                    "ChIJkTk5C-EZDTkR4xVMNDKDWaU",
                    "COMO Pizzeria & Cafe",
                    "32nd Avenue, Sector 15 Part 2, Gurugram 122001",
                    28.4617,
                    77.0497,
                    4.1,
                    ["pizza_restaurant", "restaurant"],
                    user_ratings_total=1957,
                ),
                StopCategory.restaurant,
                time(19, 50),
                time(21, 5),
                "Pizza is the right dinner between two bars: quick, shareable, and nobody has to negotiate a menu. It sits right beside The Piano Man, so you can linger until the last minute — order one more than you think you need.",
                travel_to_next_minutes=2,
                travel_mode=TravelMode.walking,
            ),
            stop(
                place(
                    "ChIJM_anaxQZDTkR9VXoQw3rakU",
                    "The Piano Man Gurugram",
                    "32nd Avenue, Sector 15 Part 2, Gurugram 122001",
                    28.4615,
                    77.0498,
                    4.4,
                    ["live_music_venue", "night_club"],
                    user_ratings_total=2922,
                ),
                StopCategory.bar,
                time(21, 7),
                time(23, 15),
                "The only room on 32nd Avenue built around a stage, with a crowd that actually listens. Check the night's line-up and set time before you go, and book a table — walk-ins end up at the bar.",
            ),
        ],
    ),
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000022"),
        title="Puzzle Room, Then Dosas",
        audience_line="For friends who'd rather argue over dosas than another round.",
        occasion=Occasion.friends,
        total_duration_minutes=185,
        total_cost_estimate=CostEstimate.mid,
        narrative=(
            "A friends plan that never needs a pitcher. Start at Mystery Rooms on Golf Course Road and "
            "spend an hour finding out who reads the clues and who just rattles the furniture. Then drive "
            "across to 32nd Avenue for dinner at Carnatic Cafe: South Indian, all vegetarian, and easy to "
            "order for a crowd. 32nd Avenue itself is an open-air lane of cafes and shops that stays "
            "open late, if you want something sweet after dinner."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJT3qGkQgZDTkR-eyLhGnwK_Q",
                    "Mystery Rooms Golf Course Road",
                    "Golf Course Road, DLF Phase 1, Gurugram 122002",
                    28.4647,
                    77.0954,
                    4.7,
                    ["amusement_center"],
                    user_ratings_total=3018,
                ),
                StopCategory.activity,
                time(16, 30),
                time(17, 45),
                "Book ahead for a start around half past four. Games run about an hour, which leaves a few minutes to compare theories before the slow evening drive to dinner.",
                travel_to_next_minutes=30,
            ),
            stop(
                place(
                    "ChIJGZNNBuYZDTkRL5JX3k88-kE",
                    "Carnatic Cafe",
                    "32nd Avenue, Sector 15, Gurugram 122001",
                    28.4624,
                    77.0505,
                    4.3,
                    ["south_indian_restaurant", "vegetarian_restaurant", "cafe"],
                    user_ratings_total=5878,
                ),
                StopCategory.restaurant,
                time(18, 20),
                time(19, 35),
                "Order dosas and a few things to pass around, with filter coffee to finish. It fills up in the evening and there can be a wait, so don't linger on the way over.",
            ),
        ],
    ),
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000025"),
        title="Loser Buys the Momos",
        audience_line="For a weeknight after work: one hour of badminton, then Galleria.",
        occasion=Occasion.friends,
        total_duration_minutes=165,
        total_cost_estimate=CostEstimate.mid,
        narrative=(
            "Get four people together and book a court at Ultrex in South City 1 for 7pm. You get an "
            "hour, which is enough for a few proper games, and nobody has to be good. Then it's about "
            "fifteen minutes by car to Galleria Market, where whoever lost buys dinner at Jalsa. The "
            "kitchen is Ladakhi and North Indian, and the momos are the reason to go. If your group "
            "would rather play pickleball, Pickle Pals in Sector 27 is about a kilometre from the market."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJTd2Q2kUZDTkRNh1SXWzVGoo",
                    "Ultrex Recreational Club",
                    "Near Unitech House, South City I, Sector 41, Gurugram 122003",
                    28.4557,
                    77.0624,
                    4.7,
                    ["athletic_field", "sports_activity_location"],
                    user_ratings_total=1224,
                ),
                StopCategory.activity,
                time(19, 0),
                time(20, 0),
                "The club's evening pay-and-play runs from 6 to 10: an hour a slot, up to six people on a court. Book ahead on the District app. Bring non-marking shoes and ask if rackets and shuttles are included; there is a Yonex shop inside if not. It has a table tennis hall too.",
                travel_to_next_minutes=15,
            ),
            stop(
                place(
                    "ChIJDdyYiuYZDTkRf7jh-lu8HJU",
                    "Jalsa Indian & Ladakhi Kitchen",
                    "First Floor, Galleria Market, DLF Phase IV, Sector 28, Gurugram 122009",
                    28.4672,
                    77.0823,
                    4.4,
                    ["tibetan_restaurant", "restaurant"],
                    user_ratings_total=922,
                ),
                StopCategory.restaurant,
                time(20, 25),
                time(21, 45),
                "On the first floor of Galleria Market, open 11am to midnight. Order the Ladakhi momos, or the Yarkandi ones, which are the giant size. Both come with a spicy sauce. Rhe-chotse is small momos in hot broth. The market has two Jalsas, so follow the map pin.",
            ),
        ],
    ),
    # ── SOLO ──
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000015"),
        title="Aravali Trails, Then Cameras",
        audience_line="For going alone: quiet trails, slow breakfast, old cameras.",
        occasion=Occasion.solo,
        total_duration_minutes=300,
        total_cost_estimate=CostEstimate.cheap,
        narrative=(
            "The Gurgaon most people drive past. Be at Aravali Biodiversity Park by half past "
            "seven — an old mining site replanted with the native forest that used to cover "
            "these hills, with trails long enough that the city noise actually drops out. Walk "
            "over to Fig on MG Road for coffee and a slow breakfast with whatever you're reading. "
            "Then Museo Camera when it opens at eleven: a museum of cameras and photography that "
            "rewards going alone, at your own pace, with nobody asking if you're done yet."
        ),
        closed_days=[
            ClosedDay(day="monday", stop_index=2),
        ],
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJ8beaD9YfDTkRLQF3QzM6QyY",
                    "Aravali Biodiversity Park",
                    "Acharya Shree Tulsi Marg, DLF Phase 3, Gurugram 122002",
                    28.4818,
                    77.1116,
                    4.6,
                    ["park", "nature_preserve"],
                    user_ratings_total=2944,
                ),
                StopCategory.attraction,
                time(7, 30),
                time(9, 0),
                "The morning session runs six to eleven, and early is when the birds are out and the trails are empty. Carry water and wear real shoes — these are trails, not a jogging track.",
                travel_to_next_minutes=10,
                travel_mode=TravelMode.walking,
            ),
            stop(
                place(
                    "ChIJjZ5VkrsZDTkR0Y3IHIU8yAE",
                    "Fig at MG",
                    "Global Gateway Towers, MG Road, Sikanderpur, Gurugram 122002",
                    28.4815,
                    77.1043,
                    4.4,
                    ["cafe"],
                    user_ratings_total=1049,
                ),
                StopCategory.cafe,
                time(9, 10),
                time(10, 47),
                "Open from 7:30 and the closest good coffee to the park. Nobody hurries a single table with a book, and after ninety minutes on the trails you've earned a proper breakfast.",
                travel_to_next_minutes=13,
            ),
            stop(
                place(
                    "ChIJEy4Nq-IZDTkR-S0-YZmI7jU",
                    "Museo Camera",
                    "Shri Ganesh Mandir Marg, DLF Phase 4, Gurugram 122009",
                    28.4697,
                    77.0804,
                    4.7,
                    ["museum"],
                    user_ratings_total=1872,
                ),
                StopCategory.attraction,
                time(11, 0),
                time(12, 30),
                "A not-for-profit museum built around a huge collection of vintage cameras, with changing photography exhibitions alongside. Opens at eleven, closed Mondays — an hour and a half alone here goes quickly.",
            ),
        ],
    ),
    # ── FAMILY ──
    Quest(
        id=uuid.UUID("20000000-0000-4000-8000-000000000016"),
        title="Sohna Road: Jump, Then Pizza",
        audience_line="For families with kids who need to bounce before they sit.",
        occasion=Occasion.family,
        total_duration_minutes=165,
        total_cost_estimate=CostEstimate.mid,
        narrative=(
            "A family evening that keeps moving, so nobody ends up bored in a food court. Start at "
            "SkyJumper on Sohna Road, where more than a hundred trampolines take the edge off the "
            "kids before anyone asks them to sit still. Then across to Joy Street for pizza at "
            "Tossin. Smaaash at Airia Mall is a short drive south of SkyJumper if the family wants a "
            "game of bowling. Dach & Nona is an ice-cream shop a few minutes from Joy Street, open "
            "till midnight."
        ),
        created_at=CREATED_AT,
        stops=[
            stop(
                place(
                    "ChIJrWQPWEXnDDkR9Qs0C1tJd_4",
                    "SkyJumper Trampoline Park",
                    "Ground Floor, ILD Trade Centre, Sohna Road, Sector 47, Gurugram 122018",
                    28.4251,
                    77.0391,
                    4.8,
                    ["amusement_park", "amusement_center"],
                    user_ratings_total=55065,
                ),
                StopCategory.activity,
                time(15, 30),
                time(16, 45),
                "The big one on Sohna Road — wall-to-wall trampolines and enough side activities that an hour disappears. Going here first means the kids burn their energy before dinner, not during it.",
                travel_to_next_minutes=15,
            ),
            stop(
                place(
                    "ChIJ86Qv_wkjDTkRxLAEP8grZl0",
                    "Tossin Pizza",
                    "Ground Floor, AIPL Joy Street, Sector 66, Gurugram 122101",
                    28.3922,
                    77.0591,
                    4.6,
                    ["pizza_restaurant", "restaurant"],
                    user_ratings_total=617,
                ),
                StopCategory.restaurant,
                time(17, 0),
                time(18, 15),
                "Pizza is the dinner nobody at the table argues with, and after the trampolines nobody wants a long menu. Order for sharing and get one more than seems sensible.",
            ),
        ],
    ),
]
