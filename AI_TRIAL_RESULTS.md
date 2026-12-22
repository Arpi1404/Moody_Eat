# AI trial: 30 plans, side by side (22 Dec 2026)

Each request was built twice on real Google data, on two private copies of the
server running the same code (branch `feature/ai-local-knowledge`): one with
the AI off, one with it on. Visitors saw neither. Distances in brackets are to
the next stop. "My read" is Claude's; please overrule it for areas you know.

## The short version

| | AI off | AI on |
|---|---|---|
| Plans with a clear fault | 10 of 30 | 10 of 30 |
| Seconds to build a plan (middle value) | 6 | 16 |
| Slowest plan | 13 s | 30 s |

- The AI **fixed 6** faulty plans, **broke 6** good ones, and 4 stayed faulty.
- My read of the 30: **7 better, 6 worse, 7 mixed, 10 the same.**
- Rebuilding 8 plans with the AI off gave the identical plan each time, so the
  differences are the AI's doing.
- **Famous spots** (the AI names, Google confirms): 72 names, 44 confirmed.
  This half mostly helped: Durgam Cheruvu, Deer Park, Lodhi Garden, Marine
  Drive, Toit, Mocambo, Peter Cat, German Bakery.
- **Plan check** (keep, swap, drop): 28 swaps and 9 drops. This half did the
  damage: swaps to places further away (7 plans) and stops dropped that should
  have stayed (4 plans).
- **Speed:** each AI question took 0.5 to 10 seconds, and about 1 in 6 got no
  answer inside 10 seconds. The same AI already fails to write the intro in
  time on about 1 plan in 3 on the current site (8-second limit).
- **The beach fix works on real data** (AI off): the beach is the walk in all
  5 coastal requests. McDonald's is gone from the Noida dinner, though
  Haldiram's took its place.

## The 30 plans

### 1. Hauz Khas Village, Delhi · friends · 21:00 · 4 stops — better
- **Off:** Lha Kitchen (2.9 km) → Level Up Bowling (1.5 km) → Honey & Dough, Malviya Nagar (1.2 km) → Fort City Brewing
- **On:** Rajinder Da Dhaba (770 m) → ate (575 m) → Hauz Khas SOCIAL
- AI swapped the dinner and the bar, dropped the far bowling. Three rides became none. 5 s → 24 s.

### 2. Hauz Khas Village, Delhi · date · Sat 13:00 · 3 stops — worse
- **Off:** Lakeview bistro 4.8★ (630 m) → ate (650 m) → Hauz Khas District Park
- **On:** MIABELLA 4.0★ (450 m) → Deer Park
- AI swapped a 4.8★ lunch for a 4.0★ one for a muddled reason and dropped dessert with no reason. Deer Park is a good call.

### 3. Connaught Place, Delhi · date · 18:00 · 3 stops — mixed
- **Off:** Central Park (200 m) → Third Wave Coffee (130 m) → The Imperial Spice
- **On:** Central Park (150 m) → The Big Chill (350 m) → Hotel Saravana Bhavan
- Coffee is better (a chain became The Big Chill). Dinner is worse for a date (a canteen-style chain the AI named itself).

### 4. Connaught Place, Delhi · family · 10:00 · 3 stops · cheap — same
- **Both:** Central Park (1.4 km) → Sita Ram Diwan Chand (420 m) → The Santosh Patisserie
- AI gave no usable answer. 3 s → 13 s for nothing.

### 5. Khan Market, Delhi · solo · 14:00 · 3 stops — mixed
- **Off:** Third Wave Coffee (1.3 km) → National Gallery of Modern Art (310 m) → National War Memorial
- **On:** Blue Tokai (970 m) → Lodhi Garden (74 m) → Bara Gumbad
- Lodhi Garden is the right walk. But Bara Gumbad is inside Lodhi Garden, so it is the same place twice.

### 6. Bandra West, Mumbai · date · 18:30 · 3 stops · splurge — mixed
- **Off:** Olive Bar and Kitchen (1.4 km) → Aromas Café (330 m) → The Little Easy
- **On:** Olive Bar and Kitchen (2.1 km) → Mary Lodge by Subko (1.4 km) → GIGI Bombay
- Better-known places, longer rides.

### 7. Colaba, Mumbai · friends · 20:30 · 3 stops — better
- **Off:** Samrat (1.1 km) → Sterling Cineplex, film till 00:03 (500 m) → Sher E Punjab Bar at 00:09
- **On:** Bagdadi (140 m) → Colaba SOCIAL
- No film ending past midnight. Two places Colaba is known for. One stop fewer.

### 8. Lower Parel, Mumbai · family · 13:00 · 3 stops — worse
- **Off:** antiSOCIAL (1.6 km) → Yaya Playzone (250 m) → Bread's Villa
- **On:** Persian Darbar, Byculla (3.2 km) → City Bakery
- AI dropped the children's activity and moved lunch to Byculla. (Off is faulty too: antiSOCIAL for a family lunch.)

### 9. Indiranagar, Bengaluru · friends · 18:00 · 4 stops — mixed
- **Off:** Gopalan Signature Mall (175 m) → Mani's Dum Biryani, KR Puram (3.6 km) → Magnolia Bakery (140 m) → PlanB
- **On:** Glen's Bakehouse at 18:00 (1 km) → Magnolia Bakery (1 km) → Toit
- Toit is the right bar. But dinner is at a bakehouse at 18:00, followed by another bakery. Dropping the first stop moved dinner before its hour: a bug in my code.

### 10. Koramangala, Bengaluru · date · 20:30 · 3 stops — same (AI silent)
- **Off:** The Rooftop (730 m) → Tim Hortons (720 m) → The Bier Library
- **On:** Nagarjuna (1.3 km) → Big Bean Cafe (60 m) → Chin Lung Resto-Bar
- Both AI questions timed out, yet the plan differs. I could not explain this one. 12 s → 25 s.

### 11. Besant Nagar, Chennai · date · 17:30 · 3 stops — worse
- **Off:** Besant Nagar Beach (610 m) → Brews & Beyond (150 m) → Murugan Idli Shop
- **On:** Edward Elliot's Beach (2.7 km) → Writer's Café (2.4 km) → Murugan Idli Shop
- A walkable evening became two rides for a better-known café.

### 12. T. Nagar, Chennai · family · 10:00 · 3 stops — same
- **Both:** Dr. Natesan Park (465 m) → Wheat Bakes (200 m) → Dr. M.G.R Memorial House

### 13. Jubilee Hills, Hyderabad · date · 19:00 · 2 stops — same
- **Both:** Mairu Bistro (340 m) → Sobremesa by ROAST
- 4 s → 23 s for no change.

### 14. Madhapur, Hyderabad · solo · 09:00 · 3 stops · cheap — mixed
- **Off:** Swamy Vivekananda Park (460 m) → Coffee Kahani Cafe (300 m) → Tanjore paintings art gallery
- **On:** Durgam Cheruvu Lake (650 m) → Hyderabadi Chai Adda
- The lake is the right walk, and the "gallery" is a shop, rightly removed. But it was dropped, not replaced.

### 15. Park Street, Kolkata · friends · 18:30 · 3 stops — mixed
- **Off:** Vojon Rosik Bangali (3.2 km) → Timezone Quest Mall (40 m) → The Irish House
- **On:** Mocambo (2.9 km) → Bowler's Deck (2.9 km) → Peter Cat
- Mocambo and Peter Cat are Park Street itself. The bowling is still a long ride, now there and back.

### 16. Koregaon Park, Pune · date · Sat 13:00 · 3 stops — better
- **Off:** Arthur's Theme (150 m) → Emmer bakery (2.1 km) → National War Memorial Southern Command
- **On:** Malaka Spice (1.1 km) → German Bakery
- Two places the area is known for; the war memorial ride is gone. One stop fewer.

### 17. C-Scheme, Jaipur · family · 17:00 · 3 stops — mixed
- **Off:** Statue Circle for 2 hours (380 m) → Thali And More (510 m) → Nothing Before Coffee
- **On:** Statue Circle for 2 hours (1.1 km) → Handi (1 km) → Krishna Bakery
- Local names replace a chain, with longer hops. Two hours at a roundabout stays in both.

### 18. Vijay Nagar, Indore · friends · 19:00 · 3 stops · cheap — same
- **Off:** The Groundbaking Co. (1.5 km) → Funplex Game Zone (60 m) → 10 Downing Street
- **On:** Vrindavan Restaurant (2.1 km) → Funplex Game Zone (60 m) → 10 Downing Street
- One swap, no real gain. The AI named nothing for Indore.

### 19. Panjim, Goa · date · 17:30 · 3 stops — worse
- **Off:** Miramar Beach (590 m) → Nanbai (70 m) → Miri
- **On:** Azad Maidan (2.3 km) → Nanbai (70 m) → Miri
- AI removed the beach at sunset, calling it a long ride. 8 s → 25 s.

### 20. Varanasi · date · 17:00 · 3 stops — worse
- **Off:** Shaheed Udyan (660 m) → K A F U S A (670 m) → Taamra
- **On:** Nehru Park, lower rated (2.2 km) → K A F U S A (670 m) → Taamra
- AI named the ghats; they stay out under the no-places-of-worship rule.

### 21. Sector 62, Noida · friends · 18:00 · 3 stops — better
- **Off:** PVR INOX (60 m) → Haldiram's, Shipra Mall (630 m) → Imperfecto
- **On:** PVR INOX (640 m) → Urban Punjab (370 m) → Imperfecto
- A counter became a sit-down dinner.

### 22. Juhu, Mumbai · family · 16:30 · 3 stops — same
- **Both:** Juhu Beach (220 m) → Shiv Sagar (650 m) → Cafe 49
- 8 s → 23 s for no change.

### 23. Williamsburg, Brooklyn · date · 18:00 · 3 stops — worse
- **Off:** Domino Park (990 m) → Qahwah House (235 m) → Sweetwater
- **On:** Domino Park (3.8 km) → Nook (2.7 km) → Lilia
- Lilia is famous, but the evening became two long rides.

### 24. Dubai Marina · friends · 20:00 · 3 stops · splurge — better
- **Off:** Bla Bla (610 m) → Roxy Cinemas, film till 00:08 (320 m) → Smoky Beach at 00:12
- **On:** Bar Du Port (2.6 km) → Smoky Beach
- No film past midnight, and a dinner that fits a splurge. One longer ride.

### 25. Madhapur, Hyderabad · date · 17:30 · 3 stops — same
- **Off:** Durgam Cheruvu Lake Front Park (350 m) → Lush Cafe (760 m) → Olive Bistro
- **On:** Durgam Cheruvu Lake (360 m) → LastHouse: By The Lake (600 m) → Olive Bistro
- Both good. The lake was already there with the AI off.

### 26. Bandra West, Mumbai · date · 17:00 · 3 stops — same
- **Both:** Jogger's Park (600 m) → Candies (740 m) → Veranda
- Both AI questions timed out. 10 s → 30 s for nothing.

### 27. Marine Drive, Mumbai · date · 17:30 · 3 stops — better
- **Off:** Girgaon Chowpatty (490 m) → Third Wave Coffee (3.4 km) → The Clearing House
- **On:** Marine Drive (2 km) → The Nutcracker (900 m) → The Clearing House
- The promenade itself, no chain coffee, shorter ride to dinner.

### 28. Juhu, Mumbai · date · 17:00 · 2 stops — same
- **Off:** Juhu Beach (240 m) → Sea Side Patio
- **On:** Juhu Beach (1.5 km) → Fable
- One swap; further away, arguably nicer.

### 29. Hauz Khas Village, Delhi · date · 16:30 · 3 stops — same
- **Off:** Hauz Khas District Park (640 m) → Got Tea (655 m) → MIABELLA
- **On:** Deer Park (210 m) → Got Tea (655 m) → MIABELLA
- Deer Park in place of the District Park. 10 s → 25 s.

### 30. Sector 29, Gurgaon · friends · 19:00 · 3 stops — better
- **Off:** Naivedyam (1.6 km) → Timezone, MGF Metropolitan Mall (130 m) → The Mozo Night Club
- **On:** Carnatic Cafe (1.4 km) → Downtown Diner & Fresh Beer Cafe
- A brewery in Sector 29 is what the area is for. One stop fewer.
