# Vocabulary topics for dynamic decks

Revision 2 · 30 December 2026 · 111 topics in 15 groups

A learner looking for **Body parts** should find *arm* at A1 and the forearm bone *radius* at C1.
A learner looking for **Anatomy** wants specialist terminology. The bone belongs to both. The arm
of a chair belongs to **Furniture**. The distance from the centre of a circle to its edge has
the specialist domain `mathematics` and needs no everyday topic.

This vocabulary applies to every dictionary language and every level. The classifier
runs separately from the entry writer. Example words illustrate meanings. They are neither
keyword rules nor a claim that every language has a corresponding entry.

## Assignment rules

1. **Classify the meaning.** Read the headword, part of speech, definition and example alongside
   its sibling senses. Apply the same test to nouns, verbs, adjectives, expressions and other
   forms. A topic may apply at any CEFR level. Keep CEFR independent.
2. **Ask whether a learner opening this deck would expect to learn this meaning.** Include
   characteristic objects, parts, people, actions and qualities. A chair arm and a zip count.
   A spoon in a story about a train does not gain a transport tag. An example can disambiguate
   the meaning but cannot supply the only connection.
3. **Choose zero to three distinct topic IDs.** Usually choose one or none. Use multiple IDs
   when the sense itself makes each use central. For a reservation explicitly covering rooms,
   tables and travel tickets, all three are useful. A generic verb such as *get* earns no
   tags merely because it can occur in all three settings. If more than three seem essential,
   flag for review and check whether the sense is too broad.
4. **Prefer the specific meaning.** Choose the most relevant topic for the direct use, then
   apply the same test independently for a second use. A food sense of *chicken* takes
   `meat_fish`, a living bird takes `animals`. A word whose meaning explicitly covers both
   may take both. For idioms and figurative uses judge the whole meaning.
5. **Keep gaps visible.** Record a confident empty decision separately from pending work and
   uncertain cases in the classifier's review records. Log recurring missing concepts with
   examples for editorial review. Never invent IDs or use a miscellaneous bucket.

## Which fields answer which questions?

| Question | Source | Example |
|---|---|---|
| What is the meaning about? | Proposed sense topics | `body_parts`, `sports` |
| Which specialist field uses it? | Existing `labels.domain`, at most one | `anatomy`, `sport` |
| How advanced is it? | Sense CEFR | A1 through C2 |
| Where and how is it used? | Regions, register, style, period and other existing labels | informal, literary, archaic |
| What kind of word is it? | Part of speech and applicable grammar | verb, countable noun |
| What does the speaker accomplish? | [Communicative functions](LEXICON_FUNCTIONS.md) | greeting, thanking, apologising, requesting |

A topic asks what a meaning is about. A function asks what a speaker does with it.
The verb *prefer* takes the topic `opinions`. A formula for stating a preference can also
take a function. The interjection *hello* can greet someone without any topic.

## Changes from draft 1

Add `opinions`, `object_qualities` and `goals`. Fold `fit` into `clothing` and `eating_drinking`
into `meals`. Those two draft IDs are retired. Neither was published.
Review the expanded scopes below, including personal details, exchanging objects, visiting,
movement, life stages and accessibility. Existing specialist domains stay unchanged.

## Catalogue

Only IDs in the first column are assignable. Group IDs in headings organise browsing.
English names are display copy and can be translated. Each boundary gives a nearby case
to check. The same spelling of an ID on two axes, such as `music`, still identifies two
different filters.

### People and relationships (`people`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `family` | Family and life stages | Kinship, age, birth, death, raising children and baby care | aunt, nappy, grow up | Weddings and funerals as events go under celebrations. |
| `relationships` | Friends and relationships | Friendship, romance, neighbours, visiting, hosting, inviting and helping people | guest, date someone, lend a hand | Use sightseeing for visiting a landmark. |
| `appearance` | Appearance | Build, complexion, hair and visible features | curly, beard, freckle | Use clothing for what someone wears. |
| `personality` | Character and behaviour | Dispositions and characteristic ways of treating others | generous, shy, cold toward someone | Use feelings for a passing state. |
| `feelings` | Feelings and moods | Emotional states, reactions and their expression | upset, miss someone, cheer up | An action that merely causes emotion is insufficient. |
| `thinking` | Thinking and learning | Attention, memory, understanding and judgement | concentrate, forget, puzzled | Use school for classroom procedures. |
| `opinions` | Opinions and preferences | Personal judgements, evaluations, agreement and preferences | prefer, excellent, agree with someone | Use feelings for emotion and thinking for cognition. Food tastes go under flavours. |
| `goals` | Goals, effort and success | Aims, opportunities, attempts, persistence and outcomes | ambition, try, give up | Timetables go under plans. Passing an exam goes under exams. |

### Body and health (`health`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `body_parts` | Body parts | Human anatomy, including internal organs and structures shared with animals | arm, lung, radius bone | An arm of a chair belongs to furniture. |
| `body_functions` | How the body works | Bodily processes, physical needs and sensations of heat and cold | breathe, hungry, feel cold | Use illness for symptoms and weather for outdoor conditions. |
| `senses` | The five senses | Perceiving through sight, sound, touch, taste and smell | hear, sniff, eyesight | An object merely seen or heard does not qualify. |
| `illness` | Illness and symptoms | Conditions, pain and symptoms | a cold, fever, ache | Use injuries for physical damage from an accident. |
| `injuries` | Injuries and first aid | Wounds, accidents and immediate care | sprain, bruise, bandage a cut | Use healthcare for clinical treatment. |
| `healthcare` | Doctors and medicines | Seeking care, diagnosis, treatments, medicines and facilities | clinic, prescription, operate on | Use jobs for the occupation and healthcare for the care role. |
| `personal_care` | Washing and grooming | Hygiene, grooming products and routines | shampoo, shave, toothbrush | Washing clothes goes under chores. |
| `exercise` | Exercise and fitness | Training for fitness, movements and equipment | stretch, jog, treadmill | Competition and game rules go under sports. |
| `sleep` | Sleep and rest | Sleeping, waking and resting | nap, dream, stay awake | Furniture used for sleeping goes under furniture. |

### Home and belongings (`home`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `housing` | Finding a home | Homes, renting, moving and ownership | flat, landlord, move in | Short stays go under accommodation. |
| `parts_of_home` | Rooms and parts of a home | Rooms, structural features and fixed fittings | kitchen, flight of stairs, balcony | Freestanding pieces go under furniture. |
| `furniture` | Furniture | Furniture and its characteristic parts | bench, wardrobe, arm of a chair | Use household_items for household linens. |
| `household_items` | Household objects | Domestic supplies, linens, containers, locks and keys | towel, key, lock | Dedicated kitchen equipment goes under kitchenware. |
| `appliances` | Home appliances | Machines for domestic tasks and their controls | fridge, washing machine, kettle | Personal digital devices go under devices. |
| `chores` | Housework and laundry | Cleaning, tidying, laundry and waste disposal | sweep, do the dishes, recycling bin | Fixing an object goes under tools_repairs. |
| `tools_repairs` | Tools and repairs | Tools, materials, maintenance and repair actions | spanner, nail, tighten a screw | Use chores for routine cleaning. |
| `garden` | Gardening | Growing and tending plants, gardens and their tools | weed a bed, potting soil, garden fork | Use plants for plant names. |

### Clothes and accessories (`dress`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `clothing` | Clothing and fit | Garments, parts, fabrics, dressing, sizes, fit and alterations | sleeve, try on, too tight | Use measurements for general dimensions and shopping for retail alone. |
| `accessories` | Footwear and accessories | Shoes, bags, jewellery and wearable accessories | boot, scarf, bracelet | Use appearance for physical features. |

### Food and drink (`food`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `produce` | Fruit and vegetables | Fruit, vegetables, edible fungi, nuts and pulses | peach, onion, lentil | A tree or plant as such goes under plants. |
| `staples` | Grains, bread and dairy | Grains, baked staples, dairy, eggs and alternatives | rice, loaf, yoghurt | Sweet pastries go under sweets. |
| `meat_fish` | Meat and seafood | Foods from meat or seafood, including cuts | beef, fillet, prawn | Use animals for the living creature. |
| `seasoning` | Flavourings and condiments | Herbs, spices, sauces, oils and seasonings | basil, vinegar, mustard | Use flavours for taste qualities. |
| `sweets` | Sweets and desserts | Confectionery, desserts and sweet baked goods | chocolate, ice cream, tart | Plain bread belongs to staples. |
| `drinks` | Drinks | Drinks and their varieties | water to drink, tea, beer | A cup belongs to kitchenware. |
| `meals` | Meals and eating | Mealtimes, prepared dishes, eating, drinking and related habits | lunch, sip, chew | Use eating_out for service and ordering and body_functions for digestion. |
| `flavours` | Taste and texture | Sensory qualities of food and drink | sour, crunchy, stale | A bitter memory does not qualify. |
| `kitchenware` | Utensils and tableware | Cookware, eating utensils and serving vessels | pan, fork, mug | Electrical equipment goes under appliances. |
| `cooking` | Preparing food | Kitchen actions, recipes and preparation methods | peel, bake, stir | Use meals for the finished dish. |
| `eating_out` | Eating out | Dining venues, reservations, ordering and service | menu, book a table, tip a waiter | Food served in a restaurant gets no automatic tag. |
| `diet` | Diets and allergies | Dietary restrictions, nutrition and food intolerance | vegan, gluten-free, calorie | A food name alone is insufficient. |

### Travel and transport (`travel`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `directions` | Finding the way | Route instructions, landmarks on routes and navigation | turn left, crossroads, map | Use position for static spatial relations. |
| `tickets` | Tickets and connections | Journey bookings, tickets, changes and delays across modes | return ticket, connection, reschedule a journey | Event tickets go under events. |
| `public_transport` | Buses and trains | Shared land transport, stops and timetables | platform, tram, change trains | A flight goes under air_travel. |
| `driving` | Cars and roads | Road vehicles, parts, driving and traffic | steering wheel, park, traffic lights | Use directions for navigating a route. |
| `walking_cycling` | Walking and cycling | Pedestrian and bicycle travel, paths and equipment | pavement, pedal, bike lane | Use exercise for fitness training. |
| `air_travel` | Air travel | Passenger flights, airports, luggage handling and air journeys | boarding gate, flight, check in | Bird flight and aircraft mechanics alone are outside scope. |
| `water_travel` | Travel by water | Boats, ports and journeys on water | ferry, sail, harbour | Fishing itself belongs to outdoor_activities. |
| `travel_documents` | Passports and borders | Travel documents, border checks and customs | passport, visa, declare goods | General identity paperwork belongs to paperwork. |
| `accommodation` | Staying away from home | Hotels, short stays, booking and guest services | hostel, reserve a room, check out | A long-term lease belongs to housing. |
| `sightseeing` | Trips and sightseeing | Holidays, luggage, tours and visitor activities | suitcase, guided tour, souvenir | A place qualifies only if visiting is central. |

### Places and services (`town`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `buildings_places` | Buildings and public places | Built places, monuments, shared spaces and neighbourhoods | castle, square, district | Use parts_of_home for individual rooms. |
| `shopping` | Shops and shopping | Retail venues, choosing, buying and returning goods | bakery, discount, exchange an item | A purchasable object alone is insufficient. |
| `payments` | Prices and payments | Prices, everyday spending, methods of payment and bills | cash, receipt, pay by card | Use banking for account operations. |
| `banking` | Banking and personal finance | Accounts, saving, borrowing and managing a budget | bank, loan, withdraw money | Corporate accounts go under business. |
| `post` | Post and delivery | Mail, parcels, shipping and collection | stamp, deliver, post office | The message itself goes under correspondence. |
| `services` | Local services | Personal services, appointments and domestic utilities | hair salon, dry cleaner’s, electricity bill | Use healthcare for medical appointments. |
| `emergencies` | Emergencies and safety | Warnings, rescue, hazards, natural disasters and urgent help | fire alarm, flood, earthquake | An ordinary illness alone is insufficient. |

### Education and work (`study`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `school` | School and the classroom | School life, teaching, subjects, homework and learning materials | pupil, homework, textbook | Use exams for assessment. |
| `exams` | Exams and qualifications | Assessment, grades and credentials | mark a test, pass an exam, diploma | Use school for routine homework. |
| `university` | College and university | Higher education, admission, campus and academic life | lecture hall, enrol, undergraduate | A subject alone belongs to school if taught as such. |
| `jobs` | Occupations | Names of professions, trades and occupational roles | nurse, engineer, cashier | Use employment for employment status. |
| `employment` | Finding and keeping a job | Recruitment, working conditions, schedules, pay and leave | CV, interview for a job, shift | Use workplace for performing the job. |
| `workplace` | At work | Workplaces, tasks, collaboration and meetings | office, colleague, deadline | A general object in an office is insufficient. |
| `business` | Running a business | Companies, trade, management, production and accounts | supplier, profit, run a firm | Personal finances belong to banking. |

### Language and communication (`communication`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `countries_languages` | Countries and languages | Country names, peoples, nationalities and language names | Brazil, Ukrainian, Portuguese | Use landscapes for natural features. |
| `language` | Using language | Words, pronunciation, handwriting, writing systems and language learning | accent, spell, translate | Language names go under countries_languages. |
| `conversation` | Conversation and calls | Speaking, listening, conversational interaction and ordinary phone calls | whisper, interrupt, answer the phone | A greeting formula alone takes a function. Use online_life for online platforms. |
| `correspondence` | Letters and messages | Personal and formal messages, written exchanges and their parts | letter, reply, signature | Delivery goes under post. |
| `news` | News and the media | Reporting, publishing news and consuming current affairs | headline, newspaper, broadcast news | Online platforms themselves go under online_life. |

### Technology and online life (`digital`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `devices` | Phones and computers | Consumer devices, components and accessories | laptop, charger, screen | Use appliances for domestic machines. |
| `software` | Apps and files | Interfaces, software, files and routine operations | menu on a screen, save a file, app | Hardware belongs to devices. |
| `internet` | Internet and accounts | Connections, websites, access, privacy and accounts | Wi-Fi, log in, password | Social interactions go under online_life. |
| `online_life` | Social media and messaging | Online social interaction, calls and content sharing | video call, share a post, follower | A general written message goes under correspondence. |

### Time and quantity (`time`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `clock` | Telling the time | Clock readings, parts of the day and time zones | noon, half past six, midnight | Use duration for elapsed time. |
| `calendar` | Dates and relative time | Calendar periods, dates, seasons and time relative to now | yesterday, soon, next year | Clock readings go under clock and intervals under duration. |
| `duration` | Duration and frequency | Elapsed time, repetition, intervals and regularity | an hour, often, daily | Clock readings go under clock. |
| `plans` | Schedules and plans | Arrangements, sequencing, punctuality and changes of plan | postpone, on time, appointment | A tense marker alone is insufficient. |
| `numbers` | Numbers and arithmetic | Cardinal and ordinal numbers, fractions and operations | seven, third, subtract | Use quantity for imprecise amounts. |
| `quantity` | Amounts and portions | Approximate amounts, portions and countable units | a few, handful, dozen | Use measurements for physical units. |
| `measurements` | Size and measurement | Dimensions, weight, volume, temperature and their units | metre, weigh, degree Celsius | Clothing fit goes under clothing. |

### Describing the world (`description`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `colours` | Colours and shades | Colours, saturation and shades | blue, pale, navy blue | A colour used only figuratively is insufficient. |
| `shapes` | Shapes and patterns | Visible forms, outlines and repeating designs | round, triangle, striped | A specialist construction such as a geometric radius is outside scope. |
| `materials` | Materials and surfaces | Substances used to make things and surface qualities | wood, steel, rough | Use flavours for food texture. |
| `object_qualities` | Physical states of things | Condition, age, temperature, weight, fullness and other physical states | broken, wet, empty | Use colours, shapes or flavours for specific qualities and measurements for measured values. |
| `position` | Position and distance | Spatial relations, orientation and relative distance | under, nearby, upside down | Use directions for route instructions. |
| `movement` | Movement and posture | Basic motion, manner, direction of motion, arrival, departure and posture | come, leave, sit down | Use directions for route instructions. Figurative price rises are outside scope. |
| `handling` | Handling and exchanging objects | Manipulating, giving, lending, borrowing, looking for, losing and finding things | carry, borrow a pen, find a key | Use banking for a financial loan. |
| `light_sound` | Light and sound | Illumination, noises and their qualities | bright, shadow, loud | Use senses for acts of perception. |

### Nature and the environment (`nature`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `weather` | Weather and temperature | Weather events and ordinary descriptions of outdoor temperature | fog, rain, cold | A cold personality goes under personality. |
| `landscapes` | Land and water | Terrain, natural features and bodies of water | mountain, river bank, lake | Built spaces go under buildings_places. |
| `animals` | Animals | Wild and domestic animals, distinctive anatomy and behaviour | fox, wing, bark | Use meat_fish for food senses. |
| `pets` | Keeping pets | Companion animals as pets, their care and equipment | puppy, lead for a dog, vet visit | Animal names alone usually take animals. |
| `plants` | Plants and trees | Plants, trees, their parts and life cycles | oak, leaf, bloom | Food senses of crops belong to produce. |
| `farming` | Farms and food production | Farms, livestock, crops, commercial fishing and food production | barn, harvest, milk a cow | Home cultivation goes under garden. |
| `space` | Sky and space | Celestial bodies and everyday sky phenomena | moon, planet, eclipse | A forecast belongs to weather. |
| `environment` | Environment and resources | Pollution, energy, conservation and climate change | recycle, drought, renewable energy | Daily forecasts go under weather. |

### Leisure, sport and culture (`leisure`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `sports` | Sports and competitions | Sports, rules, teams, equipment and competitive results | goal, referee, win a match | Fitness drills go under exercise unless sport-specific. |
| `games` | Games and play | Toys, games, gambling and play | playing card, chess, roll dice | A competitive sport takes sports. |
| `outdoor_activities` | Outdoor activities | Outdoor pursuits, equipment and the catch from a fishing trip | hike, camping tent, go fishing | Commercial fishing goes under farming. |
| `music` | Music and dance | Listening, singing, playing instruments and dancing | guitar, melody, dance | Use events for general performance arrangements. |
| `reading` | Books and reading | Books, genres, stories and reading for pleasure | novel, comic, chapter | News reporting goes under news. |
| `screen_stage` | Film, TV and theatre | Screen and stage entertainment, production and audiences | movie, episode, stage play | A general social post goes under online_life. |
| `arts_crafts` | Art, crafts and photography | Visual arts, making things and taking pictures | paint a portrait, knit, photograph | Household maintenance goes under tools_repairs. |
| `events` | Shows and live events | Public performances, reservations, admission and audiences | concert, book a performer, front row | Personal milestones go under celebrations. |
| `celebrations` | Celebrations and ceremonies | Festivals, parties, ceremonies, customs and personal milestones | wedding, funeral, name day | Time off for travel goes under sightseeing. |

### Society and public life (`society`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `paperwork` | Personal details and documents | Names, patronymics, addresses, birth dates, marital status, forms and permits | surname, be called, ID card | Use travel_documents for crossing a border. |
| `government` | Government and elections | Public institutions, leaders, voting and political activity | mayor, monarch, vote | Use law for judicial procedures. |
| `law` | Rights and the law | Legal rights, obligations, courts and legal decisions | court, sue, verdict | Use crime for the offence and police response. |
| `crime` | Crime and policing | Offences, policing, investigation and punishment | theft, arrest, prison | An ordinary loss is insufficient. |
| `community` | Community and social issues | Civic action, social conditions, migration, disability, accessibility and inclusion | volunteer, refugee, wheelchair access | Disability alone does not imply illness. |
| `beliefs` | Religion and beliefs | Worship, spiritual beliefs, practices and places of worship | pray, mosque, faith | A personal opinion alone is insufficient. |
| `conflict` | War and peace | Armed conflict, weapons, peace and their effects | bow as a weapon, arm troops, ceasefire | Personal arguments go under conversation when verbal. |

## Decisions to keep consistent across languages

These short glosses paraphrase senses in the local studio snapshot of 25 December 2026.
The assignments are proposed editorial examples. A dash means the sense was considered
and no topic selected. It says nothing about other labels.

| Language | Headword | Different meanings and their proposed topics |
|---|---|---|
| English | arm | limb → `body_parts` · chair part → `furniture` · branch of an organisation → — |
| English | goal | point scored → `sports` · frame with net → `sports` · personal aim → `goals` |
| English | cold | feeling or being cold → `body_functions`, `object_qualities`, `weather` · unfriendly → `personality` · viral illness → `illness` |
| English | menu | list of dishes → `eating_out` · interface choices → `software` |
| French | vol | theft → `crime` · passenger flight → `air_travel` · general flight through air → `movement` |
| German | Bank | bench → `furniture` · financial institution → `banking` |
| Italian | pesca | peach → `produce` · fishing activity or catch → `outdoor_activities` · prize draw → `games` |
| Dutch | vorst | frost → `weather` · ruler → `government` |
| Polish | zamek | castle → `buildings_places` · lock → `household_items` · zip → `clothing` · firearm mechanism → `conflict` |
| Portuguese | manga | sleeve → `clothing` · mango → `produce` · Japanese comic → `reading` |
| Russian | лук | onion → `produce` · bow as a weapon → `conflict` · coordinated outfit → `clothing`, `accessories` |
| Spanish | carta | letter → `correspondence` · playing card → `games` · menu → `eating_out` |
| Ukrainian | рука | limb → `body_parts` · influence → — · handwriting → `language` |
| Ukrainian | ключ | lock key → `household_items` · spanner → `tools_repairs` · key to a solution → `thinking` |
| Ukrainian | замок | castle → `buildings_places` · household lock → `household_items` · zip on clothes or bags → `clothing`, `accessories` |

A distance around a point (*radius*) takes `position`. The bone takes `body_parts`.
A booking for a room, a seat or a table takes `accommodation` and `eating_out`. Add `tickets`
only if a travel reservation is supported. The word *seat* alone could refer to a theatre.
German *leihen*, Polish *pożyczyć* and Ukrainian *позичити* each have separate A2 lending
and borrowing senses. Both directions take `handling` when ordinary objects are involved.

A translation is a cross-check, never an instruction to copy all tags. A single sense of
*рука* can cover what English divides between *hand* and *arm*. Tag its own scope once.

## From assignments to decks

- **At the doctor's** can combine `healthcare`, `illness` and `injuries`. **Sports** can combine
  topic `sports` with domain `sport`. The A2 scoring sense of *goal* has no domain, while
  the B1 frame has one. Union results by sense ID before counting.
- **Beginner body parts** can select `body_parts` through A2. **Anatomy** can select the
  specialist domain alone. Never infer a topic from every sense in a domain. A specialist
  sports contract or research method may have little value in an everyday sports deck.
- A group is the union of its topics. Intersect with language and any selected CEFR, part
  of speech or usage filters. Apply each constraint to the same sense or its owning lexeme.
  Keep personal progress on the sense across all decks.
- Start with cumulative levels, offer exact levels, rank by level and then frequency where
  available, and separate sibling senses in a session. When a selection cannot fill a study
  session, show the count and offer the broader group. Never silently add different topics.
  Keep a session stable while the published catalogue changes.

More decks can use unions. **Introducing yourself** draws vocabulary from personal details,
family, countries and jobs. **Describing people** combines appearance and personality.
**Moving house** combines housing, furniture and services. **Hobbies** can use the leisure group.
A vocabulary union is broader than a deck of expressions that perform an introduction.

## How to evaluate the design

1. Start with `body_parts`, `illness`, `furniture`, `clothing`, `produce`,
   `drinks`, `eating_out`, `public_transport`, `air_travel`, `jobs`, `colours`, `weather`,
   `animals`, `sports` and `games`. Include `opinions`, `object_qualities`, `movement` and
   `feelings` in the same pilot. Test A1–B1 verbs and adjectives in every language.
   Check the boundaries between software and internet, employment and workplace, and
   tickets and public transport before merging any of those pairs. Use the full list during
   evaluation so neighbouring topics remain available. This selection sets review priorities.
2. Use one studio classifier for existing and new senses. Keep the entry writer unchanged
   for the pilot. Group siblings together, check that every requested ID occurs exactly once,
   reject unknown or repeated tags and requeue changed meanings. Track the sense ID, input
   fingerprint, taxonomy revision and classifier version. An empty decision is a completed
   review for that input. Keep accepted annotations in the written source when implemented.
3. Sample all ten languages and levels, concentrating on A1–B1. Include random senses as
   well as ambiguous words, rare topics, empty results and likely near misses. Have two
   proficient reviewers independently label a held-out sample and settle disagreements.
   Measure precision and recall per topic and language, with sample sizes. Report random
   and targeted samples separately. Check the first 30 cards of each available pilot deck,
   or all cards if smaller, for usefulness, duplicates and order.
4. Before expanding, investigate false matches, omissions, deck sizes and disagreements.
   Split topics only when learners benefit from a narrower set and reviewers can reliably
   distinguish it. Merge confusing neighbours or clarify their boundaries. Review recurring
   gaps across languages. Do not optimise for the percentage of meanings with a topic.

## Revision policy

Treat the list as closed within a revision. Use the same IDs in every language. Display
names and group placement can change without changing membership. Keep an ID when the
meaning stays the same and never reuse a retired ID. A material boundary change, split or
merge needs a new revision, a note about affected senses and a review of saved deck filters.
Adding a topic also calls for checking previously empty senses. The schema enum and the
classifier's allowed values should eventually be derived from one studio catalogue.

For each axis keep the taxonomy version and a SHA-256 fingerprint of its classification
rules, IDs, scopes, examples and boundaries, plus a fingerprint per assignable ID. Order by
ID before hashing canonical UTF-8 JSON. Exclude display translations and group order.
Separately track the classifier prompt and output contract fingerprint, model, and hash of
the sense input including sibling context. A review record should distinguish pending,
reviewed empty, assigned and uncertain for each axis. A changed fingerprint tells us what
to inspect. Keep unaffected decisions, remap pure mergers and recheck potential new matches,
including empty decisions. Keep these details in Studio rather than exposing them on cards.

## Automatic classification at publication

The dictionary queues a headword in the transaction that accepts it. Both a
scheduled import and a word written for a reader follow that path. A failed
publication commits no work. The writer never waits for the model.

The input fingerprint is SHA-256 of compact UTF-8 JSON
`[fields, [[key, fields], ...]]` in published sibling order. Fields are the
headword, part of speech, CEFR, definition, example and domain. A matching
decision, including two empty arrays, is complete. A definition or a sibling
change invalidates that input. A change to audio or translations alone does
not. Previous tags on a surviving key stay available until the new decision
arrives. Retired keys cannot match a live deck.

Only the automatic publisher runs this loop. Both the clock and worker require
`FACTORY_ENABLED` and `LEXICON_PUBLISH_TARGETS=dictionary`. A local Studio
with the publisher key cannot compete for work with its default empty targets.
Every two minutes the production clock dispatches a short task to Studio.
It takes up to eight language batches through the publisher-signed
`/internal/lexicon/classifications/take` endpoint. Batches aim for 100 senses
and keep a headword together. Studio numbers only the pending meanings and
sends the others as context. The server question queue runs Sol at medium
effort on subscriptions only. The ledger purpose is `lexicon_classification`.
The next check collects completed responses. No plan runner is needed on
the working laptop.

The v2 prompt, topics v2 and functions v1 live together in
`src/almonium_studio/dictionary/classifier/`. Their contract matches the
full Sol run. A model answer must cover the numbered inputs exactly once in
order and have up to three distinct known IDs per axis. The signed finish
call checks keys and hashes again and skips superseded headwords. The
dictionary keeps the same batch after a timeout. Studio reuses the queued
request or its saved answer. An invalid saved answer stays held for review
with its batch ID in the worker logs. It is never replaced with empty labels.

## Publishing a completed offline export

Run `.venv/bin/python lexicon/publish_classifications.py FOLDER` with the completed
export's private `manifest.json` and `decisions.jsonl.gz` in FOLDER. This checks
the checksum and counts eligible rows. On the publisher host, supply the usual
publisher environment and add `--backend https://lexicon.almonium.com/v1`.
The publisher skips ambiguous keys and sends empty decisions too, so a rerun
can clear tags. A failed upload can be repeated. The dictionary keeps the
classifier fingerprint, both taxonomy versions and hashes, and the input
hash per sense. The index joins live senses by stable key.
Use this command for a deliberate offline pass. The automatic queue handles
new publications without an export.
