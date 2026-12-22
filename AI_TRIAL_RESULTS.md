# AI trial: 30 plans, side by side

Each request was built on real Google data on private copies of the server
running the same code (branch `feature/ai-local-knowledge`). Visitors saw
none of them. Distances in brackets are to the next stop. "My read" is
Claude's; please overrule it for areas you know.

There were three rounds. Round one (22 Dec 2026) is at the bottom: the AI
fixed 6 plans and broke 6. Its plan check was tightened for round two
(23 Dec): fixed 5, broke none. Round two also showed that the check's real
catches needed no AI, so **round three** (below) replaced it with two plain
rules and kept only the famous-spots question.

## Round three (23 Dec 2026): two plain rules in place of the AI's check

Three copies this time, each building the same 30 requests at the same
moment: **as now** (everything off), **rules** (the two plain rules, no AI),
and **rules + famous spots** (the rules, and the AI naming what the area is
known for). The AI's plan check was off everywhere.

The two rules (`PLAN_NEAR_AND_EARLY`, off unless set):

1. No stop after the first is more than 2 km from the stop before it.
2. A film is not a stop if it would end after 23:00.

### The short version

| | As now | Rules | Rules + famous spots |
|---|---|---|---|
| Hops of more than 2 km | 5 | **0** | 0 |
| Films ending after 23:00 | 2 | **0** | 0 |
| Distance across all 30 plans | 47.1 km | **32.2 km** | 33.6 km |
| Plans a stop short | 0 | 1 | 1 |
| Seconds to build a plan (middle value) | 4.5 | 4.8 | 5.0 |
| Slowest plan | 7 s | 8 s | 12 s |

The 30 were built twice that night. The second time: 5 long hops and 48.2 km
as now, 0 and 33.3 km with the rules, 3.3 s against 3.6 s. Same picture.

- **The rules alone changed 8 plans: 7 better, 1 arguable, none worse.**
  Every long ride went (Hauz Khas, Indiranagar, Park Street, Koregaon Park,
  Marine Drive) and both midnight films went (Colaba, Dubai), each with
  another stop in the film's place so the plan kept its three stops. Round
  two's AI check fixed 5 of these and left 3 plans a stop short. The
  arguable one is Indiranagar (below).
- **What the rules cost:** one plan a stop short (the Hauz Khas night out is
  3 stops, not 4: the bowling was 2.9 km off and nothing nearer was open),
  and one plainer dinner (Marine Drive, below).
- **They add no AI call**, and one more Google search only when a date's
  dinner search finds nothing near (1 plan in 30).
- **Famous spots on top of the rules** changed 15 more plans (first build;
  the AI answered 28 of 30 questions, 84 names, 48 confirmed by Google):
  **8 better, 3 mixed, 3 worse, 1 the same.**
  - Better: Deer Park (twice), High Street Phoenix, Blue Tokai, Carter Road,
    Durgam Cheruvu lake, Mondegar and Leopold in Colaba, and a games arcade
    in place of a 2.5 hour film before dinner in Noida.
  - Worse, all three the same fault: a famous restaurant put in a plan that
    had been all on foot (Bandra splurge +1.1 km, Jubilee Hills +1.4 km, Park
    Street two famous restaurants either side of a film, +2.5 km).
  - Two plans took over 10 s (10.5 and 12.4).
- **A fix for those three was written** (commit `3472dc5`): a named place to
  eat, drink, shop or play is not used if the plan with it is over 600 m more
  spread out than the rules' own plan. It passes its tests, and by that
  build's distances it would undo all three. **It could not be checked on
  real data**: see the next point.
- **The text model ran out of allowance.** On the second build it refused
  almost every call with "quota exceeded" (HTTP 429): 29 of 30 famous-spot
  questions, and the intros on all three copies. So the famous-spots column
  above is from the first build only. **The live site uses the same model
  for its intro**, and one plan built on the live site at 01:50 IST showed
  the plain built-in intro for the same reason. Plans themselves are not
  affected. If this is a daily limit it clears by itself. The trial is
  the likely cause: about 120 calls in the first build alone, on top of
  round two's earlier the same day.
  **With famous spots on, every plan asks the model twice, not once**, so a
  free allowance would run out twice as fast with real visitors.
- **Still wrong with the rules on** (none of it caused by them):
  - Marine Drive: the ride is gone, but dinner is the restaurant next door
    (Sukh Sagar, 4.1★), not a dinner for a date. A second fix searches for a
    date's dinner around the stop before it; it found only 1 place within
    2 km there, too few to use, so the plan did not change.
  - Indiranagar: all four stops are now together, but around a mall about
    3.5 km from Indiranagar itself; as now, the last two stops at least
    were in Indiranagar. The first stop is not held near the centre (a
    beach may be the ride), and a mall got the same allowance.
  - Noida: a 2.5 hour film before dinner. Jaipur: 2 hours at a roundabout.
  - Bandra splurge: on the second build the rules themselves picked Olive
    and the 1.4 km ride after it. Google's answers move from hour to hour.

### Where this leaves it

- **The two rules are ready.** 60 plans built with them on real data, none
  worse, no error, no slower.
- **Famous spots is not.** It does real good, but its fix is unchecked, it
  adds seconds to some plans, and it needs a text model that does not run
  out.

### Plans the rules changed (first build)

| # | Request | As now | With the rules |
|---|---|---|---|
| 1 | Hauz Khas, friends, 21:00, 4 stops | Lha Kitchen (2.9 km) → Level Up Bowling (1.5 km) → Honey & Dough (1.2 km) → Fort City Brewing | Lha Kitchen (280 m) → ate (575 m) → Hauz Khas SOCIAL. 3 stops |
| 7 | Colaba, friends, 20:30 | Samrat (1.1 km) → Sterling Cineplex **till 00:03** (505 m) → Sher E Punjab Bar at 00:09 | Samrat (360 m) → Geoffrey's (340 m) → 210 Degree, done by 23:03 |
| 9 | Indiranagar, friends, 18:00, 4 stops | Gopalan Mall (175 m) → Mani's Dum Biryani (**3.6 km**) → Magnolia Bakery (140 m) → PlanB | Gopalan Mall (175 m) → Mani's Dum Biryani (460 m) → Cake Fort (630 m) → Three Monkeys Brewpub |
| 15 | Park Street, friends, 18:30 | Vojon Rosik Bangali (**3.2 km**) → Timezone (40 m) → The Irish House | Vojon Rosik Bangali (12 m) → Metro INOX, out by 22:01 (6 m) → Desi Lane |
| 16 | Koregaon Park, date, Sat 13:00 | ZENZI (1.4 km) → German Bakery (**2.1 km**) → Darshan Museum | ZENZI (1.4 km) → German Bakery (1.0 km) → VHC Art Gallery |
| 24 | Dubai Marina, friends, 20:00 | Bla Bla (610 m) → Roxy Cinemas **till 00:08** (320 m) → Smoky Beach at 00:12 | Bla Bla (1.0 km) → Brass Monkey (960 m) → Smoky Beach, done by 23:21 |
| 27 | Marine Drive, date, 17:30 | Girgaon Chowpatty (490 m) → Third Wave Coffee (**3.4 km**) → The Clearing House | Girgaon Chowpatty (490 m) → Third Wave Coffee (100 m) → Sukh Sagar |
| 29 | Hauz Khas, date, 16:30 | District Park (640 m) → Got Tea (655 m) → MIABELLA 4.0★ | District Park (640 m) → Got Tea (610 m) → Lakeview bistro 4.8★ |

The other 22 plans were the same on both copies.

### Plans famous spots changed on top of the rules (first build)

| # | Request | With the rules | Rules + famous spots | My read |
|---|---|---|---|---|
| 2 | Hauz Khas, date, Sat 13:00 | … ate (650 m) → Hauz Khas District Park | … ate (240 m) → Deer Park | better |
| 4 | Connaught Place, family, 10:00, cheap | Central Park (1.4 km) → Sita Ram Diwan Chand (420 m) → The Santosh Patisserie | Central Park (200 m) → United Coffee House (340 m) → Wenger's | mixed: famous and on foot, but is it cheap? |
| 6 | Bandra, date, 18:30, splurge | Sorena (340 m) → Earth Cafe (260 m) → The Little Easy | Olive Bar and Kitchen (**1.4 km**) → Aromas Café (330 m) → The Little Easy | worse |
| 7 | Colaba, friends, 20:30 | Samrat (360 m) → Geoffrey's (340 m) → 210 Degree | Samrat (940 m) → Cafe Mondegar (150 m) → Leopold Cafe | better |
| 8 | Lower Parel, family, 13:00 | antiSOCIAL (1.6 km) → Yaya Playzone (250 m) → Bread's Villa | antiSOCIAL (720 m) → High Street Phoenix (65 m) → Mad Over Donuts | better |
| 10 | Koramangala, date, 20:30 | The Rooftop (730 m) → Tim Hortons (720 m) → The Bier Library | The Rooftop (590 m) → Blue Tokai (85 m) → The Reservoire | better |
| 11 | Besant Nagar, date, 17:30 | Besant Nagar Beach … | Edward Elliot's Beach … (the same beach) | same |
| 13 | Jubilee Hills, date, 19:00, 2 stops | The BougainVillea (115 m) → Sobremesa | Olive Bistro (**1.5 km**) → Sobremesa | worse |
| 14 | Madhapur, solo, 09:00, cheap | Vivekananda Park (460 m) → Coffee Kahani (300 m) → Tanjore art gallery | Durgam Cheruvu Lake (650 m) → Hyderabadi Chai Adda (1.1 km) → Balaji Tanjore Art Gallery | mixed: the lake, then a longer hop |
| 15 | Park Street, friends, 18:30 | Vojon Rosik Bangali (12 m) → Metro INOX (6 m) → Desi Lane | Mocambo (**1.2 km**) → Metro INOX (**1.3 km**) → Peter Cat | worse |
| 16 | Koregaon Park, date, Sat 13:00 | ZENZI (1.4 km) → German Bakery (1.0 km) → VHC Art Gallery | The Flour Works (130 m) → London Muffin Cafe (1.5 km) → VHC Art Gallery | mixed |
| 21 | Noida, friends, 18:00 | PVR INOX 18:00 to 20:30 (65 m) → Haldiram's → Imperfecto | Masti Zone 18:00 to 19:00 (45 m) → Haldiram's → Imperfecto | better |
| 25 | Madhapur, date, 17:30 | Lake Front Park (350 m) → Lush Cafe (760 m) → Olive Bistro | Durgam Cheruvu Lake (360 m) → LastHouse: By The Lake (600 m) → Olive Bistro | better (small) |
| 26 | Bandra, date, 17:00 | Jogger's Park (600 m) → Candies (740 m) → Veranda | Carter Promenade (280 m) → The Good Stuff 4.9★ (550 m) → Veranda | better |
| 29 | Hauz Khas, date, 16:30 | District Park (640 m) → Got Tea (610 m) → Lakeview bistro | Deer Park (520 m) → Seven Seeds Coffee (840 m) → Lakeview bistro | better (small) |

## Round two (23 Dec 2026): the short version

| | AI off | AI on |
|---|---|---|
| Plans with a clear fault | 10 of 30 | 5 of 30 |
| Hops of more than 2 km | 5 | 1 |
| Distance across all 30 plans | 45.7 km | 38.0 km |
| Seconds to build a plan (middle value) | 7.1 | 8.0 |
| Slowest plan | 12 s | 15 s |

- The AI **fixed 5** faulty plans and **broke none**. 5 stayed faulty.
- My read of the 30: **10 better, 0 worse, 6 mixed, 14 the same.**
  Round one was 7 better, 6 worse, 7 mixed, 10 the same.
- **Famous spots** (the AI names, Google confirms): 90 names, 53 confirmed.
  This half did most of the good: Deer Park, Lodhi Garden and Bahrisons,
  Marine Drive, Carter Road, Mocambo and Peter Cat, Toit, Olive.
- **Plan check** (keep, swap, leave out): it asked for 16 changes. The rules
  undid 5 of them as further away or lower rated. Its real wins were two
  films ending after 23:00 and two stops more than 2 km away, and **those
  two tests need no AI**: a plain rule could make them every time.
- **Still wrong with the AI on:**
  - 3 plans came back a stop short (Hauz Khas night out, Colaba, Dubai).
  - A famous dinner or bakery sometimes adds a ride to an evening that was
    all on foot (Bandra, Jubilee Hills, Koregaon Park).
  - The check still says things that are not true (a 1.6 km hop is "more
    than 2 km", a bar is "a chain"). The rules catch most of it; 2 needless
    changes got through (T. Nagar's park, Connaught Place's coffee).
  - It does not fix a 2.5 hour film before dinner (Noida) or 2 hours at a
    roundabout (Jaipur).
- **Speed:** each AI question took 0.5 to 7 s (middle value 1.5 s) and all
  60 were answered inside the 8 s limit. **Part of this is luck:** the text
  model was quicker on 23 Dec than on 22 Dec, when 1 question in 6 got no
  answer in 10 s. The rest is the code: the famous-spots question is now
  asked while the first plan is being built, and the intro is written while
  the plan is being checked.
- **Cost per plan, AI on:** 2 more calls to the text model and up to 3 more
  Google lookups by name.
- **How far to trust this:** one build of each request per side. The rules'
  own plans change from hour to hour with Google's answers (round one said
  a rebuild comes out identical; that was the server remembering Google's
  answers for 10 minutes). So a small difference in one plan can be chance.
  The totals are the safer thing to read.

### What changed in the code between the rounds

- A swap is only offered places about as near as the one picked and rated no
  more than 0.5 lower, and it is undone if the plan ends up more spread out.
- A stop may only be left out for two reasons: a film that would end after
  23:00, or a stop more than 2 km from the one before it. Never the meal, and
  never a stop before the meal (that moved dinner to 18:00 in round one).
- A far stop gets a nearer place when there is one. When there is none, the
  plan's spare stop makes up the number, and the stops after it are chosen
  again from where the plan now is.
- A beach and a confirmed famous sight cannot be swapped out. Where the
  rules find a beach and the AI names none, the beach stays the walk.
- A famous restaurant, café or bar is used only within 1.5 km of the stop
  before it. A sight inside the famous garden before it is not the next stop.
- The AI is told what suits each kind of outing (a date is not a canteen, a
  tiffin room or a mall; a family outing is not a bar).

### The 30 plans, round two

#### 1. Hauz Khas Village, Delhi · friends · 21:00 · 4 stops — better, one stop short
- **Off:** Lha Kitchen (2.9 km) → Level Up Bowling (1.5 km) → Honey & Dough, Malviya Nagar (1.2 km) → Fort City Brewing
- **On:** Lha Kitchen (280 m) → ate (575 m) → Hauz Khas SOCIAL
- The far bowling was left out, nothing nearer was found, and dessert and the bar were chosen again close by. Three rides became none. 3 stops, not 4.

#### 2. Hauz Khas Village, Delhi · date · Sat 13:00 · 3 stops — better (small)
- **Off:** Lakeview bistro 4.8★ (630 m) → ate (650 m) → Hauz Khas District Park
- **On:** Lakeview bistro 4.8★ (630 m) → ate (240 m) → Deer Park
- Deer Park is the park people go to, and it is closer. Lunch and dessert untouched (round one lost both).

#### 3. Connaught Place, Delhi · date · 18:00 · 3 stops — same
- **Off:** Central Park (200 m) → Third Wave Coffee 4.5★ (130 m) → The Imperial Spice
- **On:** Central Park (330 m) → Blue Tokai 4.2★ (240 m) → The Imperial Spice
- One coffee chain for another, a little lower rated. A needless change. Dinner stays (round one put a canteen-style chain there).

#### 4. Connaught Place, Delhi · family · 10:00 · 3 stops · cheap — same
- **Both:** Central Park (1.4 km) → Sita Ram Diwan Chand (420 m) → The Santosh Patisserie
- The check wanted Saravana Bhavan; it is further away, so the change was undone.

#### 5. Khan Market, Delhi · solo · 14:00 · 3 stops — better
- **Off:** Third Wave Coffee (1.3 km) → National Gallery of Modern Art (310 m) → National War Memorial
- **On:** Blue Tokai (100 m) → Bahrisons Booksellers (1.1 km) → Lodhi Garden
- Khan Market as a local would do it. No tomb inside the garden as a stop of its own.

#### 6. Bandra West, Mumbai · date · 18:30 · 3 stops · splurge — mixed
- **Off:** Sorena 4.7★ (340 m) → Earth Cafe (260 m) → The Little Easy
- **On:** Olive Bar and Kitchen 4.6★ (1.7 km) → Earth Cafe (260 m) → The Little Easy
- Olive is the famous dinner, but it adds a 1.7 km ride to an evening that was all on foot.

#### 7. Colaba, Mumbai · friends · 20:30 · 3 stops — mixed
- **Off:** Samrat (1.1 km) → Sterling Cineplex, film till after midnight (500 m) → Sher E Punjab Bar
- **On:** Olympia Coffee House (1.7 km) → KMC Bar & Bistro, Fort
- The film that ended after midnight is gone, and Olympia is a Colaba name. But it is 2 stops, not 3, with a ride between them, and the bar was swapped for a wrong reason (the check called it a chain).

#### 8. Lower Parel, Mumbai · family · 13:00 · 3 stops — mixed
- **Off:** antiSOCIAL (1.6 km) → Yaya Playzone (250 m) → Bread's Villa
- **On:** antiSOCIAL (770 m) → Phoenix Palladium (70 m) → Mad Over Donuts
- Closer together, and the mall is what the area is known for. But a play zone became a mall. (antiSOCIAL for a family lunch is in both.)

#### 9. Indiranagar, Bengaluru · friends · 18:00 · 4 stops — better
- **Off:** Gopalan Signature Mall (175 m) → Mani's Dum Biryani, KR Puram (3.6 km) → Magnolia Bakery (140 m) → PlanB
- **On:** Go Bowl, Signature Mall (125 m) → Mani's Dum Biryani, KR Puram (3.8 km) → Conçu (1.1 km) → Toit
- Bowling in place of "a mall", and Toit. Dinner at 19:00 (round one put it at 18:00). The long ride from KR Puram is in both: the search starts in the wrong part of town, which is the rules' fault.

#### 10. Koramangala, Bengaluru · date · 20:30 · 3 stops — better (small)
- **Off:** Nagarjuna (1.3 km) → Big Bean Cafe (60 m) → Chin Lung Resto-Bar
- **On:** Nagarjuna (30 m) → Blue Tokai 4.7★ (85 m) → The Reservoire
- Everything a minute's walk apart. An Andhra meals place for a date dinner is in both.

#### 11. Besant Nagar, Chennai · date · 17:30 · 3 stops — same
- **Off:** Besant Nagar Beach (610 m) → Brews & Beyond (150 m) → Murugan Idli Shop
- **On:** Edward Elliot's Beach (500 m) → Brews & Beyond (150 m) → Murugan Idli Shop
- The same beach under its proper name. (Round one turned this into two rides.)

#### 12. T. Nagar, Chennai · family · 10:00 · 3 stops — same
- **Off:** Dr. Natesan Park 4.4★ (465 m) → Wheat Bakes (200 m) → Dr. M.G.R Memorial House
- **On:** Panagal Park 4.1★ (430 m) → Geetham Veg Restaurant (580 m) → Wheat Bakes
- The check wrongly called the first park a long ride. It may not be left out, so it got the next best. A needless change, though the plan is about as good: Panagal Park is the middle of T. Nagar and the plan gained a lunch.

#### 13. Jubilee Hills, Hyderabad · date · 19:00 · 2 stops — mixed
- **Off:** The BougainVillea 4.4★ (115 m) → Sobremesa by ROAST
- **On:** Olive Bistro & Bar 4.3★ (1.5 km) → Sobremesa by ROAST
- Olive Bistro is the lakeside date place, but dessert is now a ride away, not next door. (Before the AI was told what suits a date, it put a tiffin room here.)

#### 14. Madhapur, Hyderabad · solo · 09:00 · 3 stops · cheap — mixed
- **Off:** Swamy Vivekananda Park (460 m) → Coffee Kahani Cafe 4.4★ (300 m) → Tanjore paintings art gallery
- **On:** Durgam Cheruvu Lake (650 m) → Hyderabadi Chai Adda 4.1★ (1.1 km) → Balaji Tanjore Art Gallery
- The lake is the right morning walk. The rest is no better: a lower rated tea stall and another painting shop, further apart.

#### 15. Park Street, Kolkata · friends · 18:30 · 3 stops — better
- **Off:** Vojon Rosik Bangali (3.2 km) → Timezone Quest Mall (40 m) → The Irish House
- **On:** Mocambo (100 m) → Peter Cat (200 m) → Cafe Florista
- Park Street itself, all on foot. The far arcade was left out and the spare stop made up the number. Two famous restaurants in a row is odd: Peter Cat is filling the drinks stop.

#### 16. Koregaon Park, Pune · date · Sat 13:00 · 3 stops — mixed, leaning worse
- **Off:** Arthur's Theme (150 m) → Emmer bakery 4.7★ (2.1 km) → National War Memorial Southern Command
- **On:** Arthur's Theme (1.2 km) → German Bakery 4.2★ (1.9 km) → National War Memorial Southern Command
- German Bakery is the area's name, but it is lower rated and adds a ride. The ride to the war memorial stays. The slowest plan: 15 s.

#### 17. C-Scheme, Jaipur · family · 17:00 · 3 stops — same
- **Both:** Statue Circle for 2 hours (380 m) → Thali And More (510 m) → Nothing Before Coffee
- Two hours at a roundabout is in both.

#### 18. Vijay Nagar, Indore · friends · 19:00 · 3 stops · cheap — same
- **Both:** The Groundbaking Co. (1.5 km) → Funplex Game Zone (60 m) → 10 Downing Street

#### 19. Panjim, Goa · date · 17:30 · 3 stops — same
- **Both:** Miramar Beach (590 m) → Nanbai (70 m) → Miri
- The beach stays. (Round one removed it.)

#### 20. Varanasi · date · 17:00 · 3 stops — same
- **Both:** Shaheed Udyan (660 m) → K A F U S A (670 m) → Taamra
- The AI named three ghats; they stay out under the no-places-of-worship rule. Its change to the park was undone as further away.

#### 21. Sector 62, Noida · friends · 18:00 · 3 stops — same
- **Both:** PVR INOX, a 2.5 hour film before dinner (60 m) → Haldiram's, Shipra Mall (630 m) → Imperfecto
- The check tried to move the film; the place offered was further off, so it was undone. A counter for dinner is in both.

#### 22. Juhu, Mumbai · family · 16:30 · 3 stops — same
- **Both:** Juhu Beach (220 m) → Shiv Sagar (650 m) → Cafe 49
- The AI named a park and a theatre; the beach stays the walk.

#### 23. Williamsburg, Brooklyn · date · 18:00 · 3 stops — same
- **Both:** Domino Park (990 m) → Qahwah House (235 m) → Sweetwater
- (Round one made this two long rides.)

#### 24. Dubai Marina · friends · 20:00 · 3 stops · splurge — better, one stop short
- **Off:** Bla Bla (610 m) → Roxy Cinemas, film till after midnight (320 m) → Smoky Beach
- **On:** Bla Bla (320 m) → Smoky Beach
- The film that ended after 23:00 is left out. 2 stops, not 3.

#### 25. Madhapur, Hyderabad · date · 17:30 · 3 stops — same
- **Off:** Durgam Cheruvu Lake Front Park (350 m) → Lush Cafe (760 m) → Olive Bistro
- **On:** Durgam Cheruvu Lake (360 m) → LastHouse: By The Lake (600 m) → Olive Bistro
- Both good.

#### 26. Bandra West, Mumbai · date · 17:00 · 3 stops — better (small)
- **Off:** Jogger's Park (600 m) → Candies (740 m) → Veranda
- **On:** Carter Promenade (280 m) → The Good Stuff 4.9★ (550 m) → Veranda
- The sea-facing promenade and shorter walks. Candies is a Bandra name too, so this one is a matter of taste.

#### 27. Marine Drive, Mumbai · date · 17:30 · 3 stops — better
- **Off:** Girgaon Chowpatty (490 m) → Third Wave Coffee 4.6★ (3.4 km) → The Clearing House
- **On:** Marine Drive (520 m) → Beat House Cafe 4.1★ (1.4 km) → The Clearing House
- The promenade itself, and the ride to dinner falls from 3.4 km to 1.4 km. The café is weaker.

#### 28. Juhu, Mumbai · date · 17:00 · 2 stops — same
- **Both:** Juhu Beach (605 m) → Razzberry Rhinoceros

#### 29. Hauz Khas Village, Delhi · date · 16:30 · 3 stops — better
- **Off:** Hauz Khas District Park (640 m) → Got Tea 4.5★ (655 m) → MIABELLA 4.0★
- **On:** Deer Park (520 m) → Seven Seeds Coffee 4.1★ (840 m) → Lakeview bistro 4.8★
- A much better dinner by the lake, and the right park. The coffee stop is weaker.

#### 30. Sector 29, Gurgaon · friends · 19:00 · 3 stops — same
- **Both:** Naivedyam (1.6 km) → Timezone, MGF Metropolitan Mall (130 m) → The Mozo Night Club
- The check called the arcade a long ride (it is 1.6 km). The place offered instead was lower rated, so the change was undone.

---

## Round one (22 Dec 2026)

The first try, kept for the record. Same 30 requests, the AI's plan check
as first written, 10 s limit per question.

### The short version

| | AI off | AI on |
|---|---|---|
| Plans with a clear fault | 10 of 30 | 10 of 30 |
| Seconds to build a plan (middle value) | 6 | 16 |
| Slowest plan | 13 s | 30 s |

- The AI **fixed 6** faulty plans, **broke 6** good ones, and 4 stayed faulty.
- My read of the 30: **7 better, 6 worse, 7 mixed, 10 the same.**
- Rebuilding 8 plans with the AI off gave the identical plan each time.
  **Corrected on 23 Dec:** that was the server remembering Google's answers
  for 10 minutes. Built a day later, the rules' own plans differ in places
  (Bandra, Koramangala), so not every difference below was the AI's doing.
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

### The 30 plans

#### 1. Hauz Khas Village, Delhi · friends · 21:00 · 4 stops — better
- **Off:** Lha Kitchen (2.9 km) → Level Up Bowling (1.5 km) → Honey & Dough, Malviya Nagar (1.2 km) → Fort City Brewing
- **On:** Rajinder Da Dhaba (770 m) → ate (575 m) → Hauz Khas SOCIAL
- AI swapped the dinner and the bar, dropped the far bowling. Three rides became none. 5 s → 24 s.

#### 2. Hauz Khas Village, Delhi · date · Sat 13:00 · 3 stops — worse
- **Off:** Lakeview bistro 4.8★ (630 m) → ate (650 m) → Hauz Khas District Park
- **On:** MIABELLA 4.0★ (450 m) → Deer Park
- AI swapped a 4.8★ lunch for a 4.0★ one for a muddled reason and dropped dessert with no reason. Deer Park is a good call.

#### 3. Connaught Place, Delhi · date · 18:00 · 3 stops — mixed
- **Off:** Central Park (200 m) → Third Wave Coffee (130 m) → The Imperial Spice
- **On:** Central Park (150 m) → The Big Chill (350 m) → Hotel Saravana Bhavan
- Coffee is better (a chain became The Big Chill). Dinner is worse for a date (a canteen-style chain the AI named itself).

#### 4. Connaught Place, Delhi · family · 10:00 · 3 stops · cheap — same
- **Both:** Central Park (1.4 km) → Sita Ram Diwan Chand (420 m) → The Santosh Patisserie
- AI gave no usable answer. 3 s → 13 s for nothing.

#### 5. Khan Market, Delhi · solo · 14:00 · 3 stops — mixed
- **Off:** Third Wave Coffee (1.3 km) → National Gallery of Modern Art (310 m) → National War Memorial
- **On:** Blue Tokai (970 m) → Lodhi Garden (74 m) → Bara Gumbad
- Lodhi Garden is the right walk. But Bara Gumbad is inside Lodhi Garden, so it is the same place twice.

#### 6. Bandra West, Mumbai · date · 18:30 · 3 stops · splurge — mixed
- **Off:** Olive Bar and Kitchen (1.4 km) → Aromas Café (330 m) → The Little Easy
- **On:** Olive Bar and Kitchen (2.1 km) → Mary Lodge by Subko (1.4 km) → GIGI Bombay
- Better-known places, longer rides.

#### 7. Colaba, Mumbai · friends · 20:30 · 3 stops — better
- **Off:** Samrat (1.1 km) → Sterling Cineplex, film till 00:03 (500 m) → Sher E Punjab Bar at 00:09
- **On:** Bagdadi (140 m) → Colaba SOCIAL
- No film ending past midnight. Two places Colaba is known for. One stop fewer.

#### 8. Lower Parel, Mumbai · family · 13:00 · 3 stops — worse
- **Off:** antiSOCIAL (1.6 km) → Yaya Playzone (250 m) → Bread's Villa
- **On:** Persian Darbar, Byculla (3.2 km) → City Bakery
- AI dropped the children's activity and moved lunch to Byculla. (Off is faulty too: antiSOCIAL for a family lunch.)

#### 9. Indiranagar, Bengaluru · friends · 18:00 · 4 stops — mixed
- **Off:** Gopalan Signature Mall (175 m) → Mani's Dum Biryani, KR Puram (3.6 km) → Magnolia Bakery (140 m) → PlanB
- **On:** Glen's Bakehouse at 18:00 (1 km) → Magnolia Bakery (1 km) → Toit
- Toit is the right bar. But dinner is at a bakehouse at 18:00, followed by another bakery. Dropping the first stop moved dinner before its hour: a bug in my code.

#### 10. Koramangala, Bengaluru · date · 20:30 · 3 stops — same (AI silent)
- **Off:** The Rooftop (730 m) → Tim Hortons (720 m) → The Bier Library
- **On:** Nagarjuna (1.3 km) → Big Bean Cafe (60 m) → Chin Lung Resto-Bar
- Both AI questions timed out, yet the plan differs. 12 s → 25 s. **Explained on 23 Dec:** the rules' own plan for this request changes with Google's answers; the AI-off side gave this same "On" plan a day later.

#### 11. Besant Nagar, Chennai · date · 17:30 · 3 stops — worse
- **Off:** Besant Nagar Beach (610 m) → Brews & Beyond (150 m) → Murugan Idli Shop
- **On:** Edward Elliot's Beach (2.7 km) → Writer's Café (2.4 km) → Murugan Idli Shop
- A walkable evening became two rides for a better-known café.

#### 12. T. Nagar, Chennai · family · 10:00 · 3 stops — same
- **Both:** Dr. Natesan Park (465 m) → Wheat Bakes (200 m) → Dr. M.G.R Memorial House

#### 13. Jubilee Hills, Hyderabad · date · 19:00 · 2 stops — same
- **Both:** Mairu Bistro (340 m) → Sobremesa by ROAST
- 4 s → 23 s for no change.

#### 14. Madhapur, Hyderabad · solo · 09:00 · 3 stops · cheap — mixed
- **Off:** Swamy Vivekananda Park (460 m) → Coffee Kahani Cafe (300 m) → Tanjore paintings art gallery
- **On:** Durgam Cheruvu Lake (650 m) → Hyderabadi Chai Adda
- The lake is the right walk, and the "gallery" is a shop, rightly removed. But it was dropped, not replaced.

#### 15. Park Street, Kolkata · friends · 18:30 · 3 stops — mixed
- **Off:** Vojon Rosik Bangali (3.2 km) → Timezone Quest Mall (40 m) → The Irish House
- **On:** Mocambo (2.9 km) → Bowler's Deck (2.9 km) → Peter Cat
- Mocambo and Peter Cat are Park Street itself. The bowling is still a long ride, now there and back.

#### 16. Koregaon Park, Pune · date · Sat 13:00 · 3 stops — better
- **Off:** Arthur's Theme (150 m) → Emmer bakery (2.1 km) → National War Memorial Southern Command
- **On:** Malaka Spice (1.1 km) → German Bakery
- Two places the area is known for; the war memorial ride is gone. One stop fewer.

#### 17. C-Scheme, Jaipur · family · 17:00 · 3 stops — mixed
- **Off:** Statue Circle for 2 hours (380 m) → Thali And More (510 m) → Nothing Before Coffee
- **On:** Statue Circle for 2 hours (1.1 km) → Handi (1 km) → Krishna Bakery
- Local names replace a chain, with longer hops. Two hours at a roundabout stays in both.

#### 18. Vijay Nagar, Indore · friends · 19:00 · 3 stops · cheap — same
- **Off:** The Groundbaking Co. (1.5 km) → Funplex Game Zone (60 m) → 10 Downing Street
- **On:** Vrindavan Restaurant (2.1 km) → Funplex Game Zone (60 m) → 10 Downing Street
- One swap, no real gain. The AI named nothing for Indore.

#### 19. Panjim, Goa · date · 17:30 · 3 stops — worse
- **Off:** Miramar Beach (590 m) → Nanbai (70 m) → Miri
- **On:** Azad Maidan (2.3 km) → Nanbai (70 m) → Miri
- AI removed the beach at sunset, calling it a long ride. 8 s → 25 s.

#### 20. Varanasi · date · 17:00 · 3 stops — worse
- **Off:** Shaheed Udyan (660 m) → K A F U S A (670 m) → Taamra
- **On:** Nehru Park, lower rated (2.2 km) → K A F U S A (670 m) → Taamra
- AI named the ghats; they stay out under the no-places-of-worship rule.

#### 21. Sector 62, Noida · friends · 18:00 · 3 stops — better
- **Off:** PVR INOX (60 m) → Haldiram's, Shipra Mall (630 m) → Imperfecto
- **On:** PVR INOX (640 m) → Urban Punjab (370 m) → Imperfecto
- A counter became a sit-down dinner.

#### 22. Juhu, Mumbai · family · 16:30 · 3 stops — same
- **Both:** Juhu Beach (220 m) → Shiv Sagar (650 m) → Cafe 49
- 8 s → 23 s for no change.

#### 23. Williamsburg, Brooklyn · date · 18:00 · 3 stops — worse
- **Off:** Domino Park (990 m) → Qahwah House (235 m) → Sweetwater
- **On:** Domino Park (3.8 km) → Nook (2.7 km) → Lilia
- Lilia is famous, but the evening became two long rides.

#### 24. Dubai Marina · friends · 20:00 · 3 stops · splurge — better
- **Off:** Bla Bla (610 m) → Roxy Cinemas, film till 00:08 (320 m) → Smoky Beach at 00:12
- **On:** Bar Du Port (2.6 km) → Smoky Beach
- No film past midnight, and a dinner that fits a splurge. One longer ride.

#### 25. Madhapur, Hyderabad · date · 17:30 · 3 stops — same
- **Off:** Durgam Cheruvu Lake Front Park (350 m) → Lush Cafe (760 m) → Olive Bistro
- **On:** Durgam Cheruvu Lake (360 m) → LastHouse: By The Lake (600 m) → Olive Bistro
- Both good. The lake was already there with the AI off.

#### 26. Bandra West, Mumbai · date · 17:00 · 3 stops — same
- **Both:** Jogger's Park (600 m) → Candies (740 m) → Veranda
- Both AI questions timed out. 10 s → 30 s for nothing.

#### 27. Marine Drive, Mumbai · date · 17:30 · 3 stops — better
- **Off:** Girgaon Chowpatty (490 m) → Third Wave Coffee (3.4 km) → The Clearing House
- **On:** Marine Drive (2 km) → The Nutcracker (900 m) → The Clearing House
- The promenade itself, no chain coffee, shorter ride to dinner.

#### 28. Juhu, Mumbai · date · 17:00 · 2 stops — same
- **Off:** Juhu Beach (240 m) → Sea Side Patio
- **On:** Juhu Beach (1.5 km) → Fable
- One swap; further away, arguably nicer.

#### 29. Hauz Khas Village, Delhi · date · 16:30 · 3 stops — same
- **Off:** Hauz Khas District Park (640 m) → Got Tea (655 m) → MIABELLA
- **On:** Deer Park (210 m) → Got Tea (655 m) → MIABELLA
- Deer Park in place of the District Park. 10 s → 25 s.

#### 30. Sector 29, Gurgaon · friends · 19:00 · 3 stops — better
- **Off:** Naivedyam (1.6 km) → Timezone, MGF Metropolitan Mall (130 m) → The Mozo Night Club
- **On:** Carnatic Cafe (1.4 km) → Downtown Diner & Fresh Beer Cafe
- A brewery in Sector 29 is what the area is for. One stop fewer.
