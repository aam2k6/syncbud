# M2 review page: hobby seeds and linking test sets (for Akul, 2026-12-24)

Both are DRAFT until you approve them. Sources: `data/seeds/hobby_seeds.src.yaml` (you edit
this), resolved into `services/core/syncbud_core/profiler/data/hobby_seeds.yaml`; linking sets
in `evals/golden/hobby_linking*.jsonl`.

## Seeds: 381 hobbies, each a Wikidata item (QID) with a sourced description

| Category | Seeds | First 12 chips (shown on the card; the rest are found by search) |
|---|---|---|
| TV and film | 32 | Star Wars, The Office, Breaking Bad, Marvel Cinematic Universe, Stranger Things, Studio Ghibli, Sherlock, Friends, Game of Thrones, The Simpsons, Doctor Who, Star Trek |
| Anime and manga | 31 | One Piece, Naruto, Attack on Titan, Demon Slayer, My Hero Academia, Dragon Ball, Pokémon, Death Note, Fullmetal Alchemist, Jujutsu Kaisen, Spy × Family, Chainsaw Man |
| Sports | 32 | Football (soccer), Basketball, Cricket, Tennis, Badminton, Baseball, American football, Rugby, Volleyball, Table tennis, Golf, Formula One |
| Music | 32 | Guitar, Piano, Drum kit, Violin, Singing, Hip-hop, Jazz, Rock music, Pop music, Classical music, Electronic dance music, K-pop |
| Games | 31 | Chess, Minecraft, Fortnite, League of Legends, The Legend of Zelda, Super Mario, Pokémon, Tetris, Among Us, Roblox, Valorant, Counter-Strike |
| Books and stories | 32 | Harry Potter, The Lord of the Rings, The Hunger Games, Percy Jackson & the Olympians, A Song of Ice and Fire, Sherlock Holmes, Pride and Prejudice, Nineteen Eighty-Four, Dune, The Hitchhiker's Guide to the Galaxy, Discworld, The Chronicles of Narnia |
| Cooking and food | 32 | Baking, Sourdough, Bread, Pizza, Sushi, Barbecue, Coffee, Tea, Cake decorating, Pastry, Curry, Ramen |
| Fitness and outdoors | 32 | Running, Hiking, Rock climbing, Bouldering, Yoga, Weight training, CrossFit, Calisthenics, Pilates, Marathon, Cycling, Mountain biking |
| Art and craft | 32 | Drawing, Painting, Watercolour, Knitting, Crocheting, Sewing, Embroidery, Origami, Pottery, Calligraphy, Photography, Sculpture |
| Tech and making | 32 | Computer programming, Arduino, Raspberry Pi, 3D printing, Robotics, Video game development, Web development, Electronics, Amateur radio, Drone racing, Drone, Microcontroller |
| Science and nature | 32 | Astronomy, Birdwatching, Gardening, Dinosaur, Space exploration, Amateur astronomy, Botany, Entomology, Marine biology, Geology, Volcano, Weather |
| Something else | 31 | Magic, Juggling, Lego, Genealogy, Philately, Coin collecting, Trading card, Escape room, Puzzle, Crossword, Stand-up comedy, Improv |

Pre-warm: 372 of 381 ready, 9 thin (too little source text; they get the archetype fallback).

**10 random seeds** (fixed seed 20261224): JoJo's Bizarre Adventure (manga series) · Ramen ·
Geocaching · Car tuning · Photography · Animal Crossing · Better Call Saul · The Hunger Games ·
Genetics · Meditation.

**Unsure, your call:**
1. Near-duplicates on the same card: Drone racing / Drone; Astronomy / Amateur astronomy.
   Further down: Birdwatching / Ornithology, Barbecue / Grilling, Pottery / Ceramic art,
   Weather / Meteorology, Fossil / Paleontology. I'd drop the second of each pair, then add
   new picks to keep 30+ seeds in each category.
2. "Pokémon" is a chip in both Anime (the TV series) and Games (the franchise): two items
   with the same name. Rename the anime one "Pokémon (anime)"?
3. Real people as hobbies: Taylor Swift, The Beatles, BTS, Beyoncé, Ed Sheeran, Queen,
   Christopher Nolan. Fine as fandoms, but you may prefer genres only.
4. Odd fits: Comics artist (a job; "Comics" is already in Books), Personal computer,
   Motorcycle, Black hole, YouTube, Ancient Egypt / Ancient Rome under Something else.
5. Three source titles didn't resolve and were left out: Vinland Saga, Overwatch (video game),
   Learning languages. I'd fix the titles or swap them for other picks.
6. Display names (D-064): 13 curated overrides, listed in the source file under `display:`.

## Linking test sets: 156 learner phrases with the expected Wikipedia item

| Set | Cases | Per category | Status |
|---|---|---|---|
| Golden (tuning) | 60 | 5 each | used for development |
| Held-out 1-4 | 4 × 24 | 1-3 each | all four measured once, so spent |

Results: held-out top-1 0.667-0.792, target 0.85 (D-054..D-057). The next attempt needs a
fresh held-out 5, written and frozen after you decide the convention below.

**10 random cases** (phrase → expected): haiku → Haiku · pencil drawing → Drawing · rust
programming → Rust (programming language) · tarot reading → Tarot card reading · skyrim →
The Elder Scrolls V: Skyrim · agatha christie novels → Agatha Christie · berserk → Berserk
(manga) · dinosaurs → Dinosaur · amigurumi → Amigurumi · great british bake off → The Great
British Bake Off.

**Unsure:** "pencil drawing → Drawing" is exactly the convention question: an item named
"pencil drawing" exists too. I wrote the expected answers alone; a second reader on ~20 cases
would catch my bias.

## The answer-key decision (needs you)

When a learner types "pencil drawing", Wikidata has both an exact, narrower item ("pencil
drawing") and the broader article ("Drawing"). My answer keys expect the broader one, so the
model is marked wrong for picking the exact match. That accounts for many held-out misses.
**Recommendation:** count an exact-name item with an English Wikipedia article as correct,
and keep a different thing (robot kit for "electronics kits") wrong. It matches what the
learner meant. A thin narrow article already falls back safely. Measure it only on a fresh
held-out 5, never by re-scoring the old sets.
