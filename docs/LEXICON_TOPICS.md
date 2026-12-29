# Vocabulary topics for dynamic decks

Design draft 1 · 30 December 2026 · 110 topics in 15 groups

A learner looking for **Body parts** should find *arm* at A1 and the forearm bone *radius* at C1.
A learner looking for **Anatomy** wants specialist terminology. The bone belongs to both. The arm
of a chair belongs to **Furniture**. The distance from the centre of a circle to its edge has
the specialist domain `mathematics` and needs no everyday topic.

This is a proposed editorial vocabulary for all dictionary languages. It changes no entry,
schema, writer prompt or public API. Example words illustrate meanings. They are neither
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
| What does the speaker accomplish? | Possible future communicative functions | greeting, thanking, apologising, requesting |

Greetings and requests are valuable practice material. A future function filter could find
them across settings. A phrase meaning “please bring the bill” can already take `eating_out`
and `payments` regardless of whether a request filter exists. A greetings deck should not be
inferred from `conversation`.

## Catalogue

Only IDs in the first column are assignable. Group IDs in headings organise browsing.
English names are display copy and can be translated. Each boundary gives a nearby case
to check. The same spelling of an ID on two axes, such as `music`, still identifies two
different filters.

### People and relationships (`people`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `family` | Family and life stages | Kinship, generations and stages of life | aunt, toddler, grow up | A wedding as an event goes under celebrations. |
| `relationships` | Friends and relationships | Friendship, romance, neighbours and social bonds | best friend, date someone, break up | Use family for a purely kinship term. |
| `appearance` | Appearance | Build, complexion, hair and visible features | curly, beard, freckle | Use clothing for what someone wears. |
| `personality` | Character and behaviour | Dispositions and characteristic ways of treating others | generous, shy, cold toward someone | Use feelings for a passing state. |
| `feelings` | Feelings and moods | Emotional states, reactions and their expression | upset, miss someone, cheer up | An action that merely causes emotion is insufficient. |
| `thinking` | Thinking and learning | Attention, memory, understanding and judgement | concentrate, forget, puzzled | Use school for classroom procedures. |

### Body and health (`health`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `body_parts` | Body parts | Human anatomy, including internal organs and structures shared with animals | arm, lung, radius bone | An arm of a chair belongs to furniture. |
| `body_functions` | How the body works | Ordinary bodily processes and physical needs | breathe, thirsty, sweat | Use illness for signs of sickness. |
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
| `clothing` | Clothing | Garments, parts, fabrics and dressing | sleeve, zip, put on | Use shopping for the sales context alone. |
| `accessories` | Footwear and accessories | Shoes, bags, jewellery and wearable accessories | boot, scarf, bracelet | Use appearance for physical features. |
| `fit` | Size and fit | Garment sizes, fit and alterations | try on, too tight, shorten a hem | General dimensions go under measurements. |

### Food and drink (`food`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `produce` | Fruit and vegetables | Fruit, vegetables, edible fungi and pulses | peach, onion, lentil | A tree or plant as such goes under plants. |
| `staples` | Grains, bread and dairy | Grains, baked staples, dairy, eggs and alternatives | rice, loaf, yoghurt | Sweet pastries go under sweets. |
| `meat_fish` | Meat and seafood | Foods from meat or seafood, including cuts | beef, fillet, prawn | Use animals for the living creature. |
| `seasoning` | Flavourings and condiments | Herbs, spices, sauces, oils and seasonings | basil, vinegar, mustard | Use flavours for taste qualities. |
| `sweets` | Sweets and desserts | Confectionery, desserts and sweet baked goods | chocolate, ice cream, tart | Plain bread belongs to staples. |
| `drinks` | Drinks | Drinks and their varieties | water to drink, tea, beer | A cup belongs to kitchenware. |
| `eating_drinking` | Eating and drinking | Taking food or drink and related actions | eat, sip, chew | Use body_functions for digestion. |
| `meals` | Meals and dishes | Mealtimes, prepared dishes and eating habits | lunch, soup, snack | Use eating_out for service and ordering. |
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
| `emergencies` | Emergencies and safety | Warnings, rescue, hazards and urgent help | fire alarm, evacuate, ambulance | An ordinary illness alone is insufficient. |

### Education and work (`study`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `school` | School and the classroom | School life, teaching, subjects and learning materials | pupil, timetable, textbook | Ordinary thinking skills go under thinking. |
| `exams` | Exams and qualifications | Assignments, assessment, grades and credentials | homework, pass an exam, diploma | Use school for everyday classroom activity. |
| `university` | College and university | Higher education, admission, campus and academic life | lecture hall, enrol, undergraduate | A subject alone belongs to school if taught as such. |
| `jobs` | Occupations | Names of professions, trades and occupational roles | nurse, engineer, cashier | Use employment for employment status. |
| `employment` | Finding and keeping a job | Recruitment, working conditions, schedules, pay and leave | CV, interview for a job, shift | Use workplace for performing the job. |
| `workplace` | At work | Workplaces, tasks, collaboration and meetings | office, colleague, deadline | A general object in an office is insufficient. |
| `business` | Running a business | Companies, trade, management, production and accounts | supplier, profit, run a firm | Personal finances belong to banking. |

### Language and communication (`communication`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `countries_languages` | Countries and languages | Country names, peoples, nationalities and language names | Brazil, Ukrainian, Portuguese | Use landscapes for natural features. |
| `language` | Using language | Words, pronunciation, writing systems and language learning | accent, spell, translate | Language names go under countries_languages. |
| `conversation` | Conversation | Speaking, listening to others and conversational interaction | whisper, interrupt, ask a question | Greetings as formulas belong to a future function filter. |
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
| `calendar` | Dates and seasons | Days, months, dates, seasons and calendar periods | Monday, spring, next year | Weather conditions go under weather. |
| `duration` | Duration and frequency | Elapsed time, repetition, intervals and regularity | an hour, often, daily | Clock readings go under clock. |
| `plans` | Schedules and plans | Arrangements, sequencing, punctuality and changes of plan | postpone, on time, appointment | A tense marker alone is insufficient. |
| `numbers` | Numbers and arithmetic | Cardinal and ordinal numbers, fractions and operations | seven, third, subtract | Use quantity for imprecise amounts. |
| `quantity` | Amounts and portions | Approximate amounts, portions and countable units | a few, handful, dozen | Use measurements for physical units. |
| `measurements` | Size and measurement | Dimensions, weight, volume, temperature and their units | metre, weigh, degree Celsius | Clothing fit goes under fit. |

### Describing the world (`description`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `colours` | Colours and shades | Colours, saturation and shades | blue, pale, navy blue | A colour used only figuratively is insufficient. |
| `shapes` | Shapes and patterns | Visible forms, outlines and repeating designs | round, triangle, striped | A specialist construction such as a geometric radius is outside scope. |
| `materials` | Materials and surfaces | Substances used to make things and surface qualities | wood, steel, rough | Use flavours for food texture. |
| `position` | Position and distance | Spatial relations, orientation and relative distance | under, nearby, upside down | Use directions for route instructions. |
| `movement` | Movement and posture | Basic motion, body positions and changes of position | sit down, bend, jump | A figurative rise in prices is outside scope. |
| `handling` | Handling objects | Basic actions involving physical objects | lift, carry, fold | A specialized activity alone goes to its own topic. |
| `light_sound` | Light and sound | Illumination, noises and their qualities | bright, shadow, loud | Use senses for acts of perception. |

### Nature and the environment (`nature`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `weather` | Weather and temperature | Weather events and ordinary descriptions of outdoor temperature | fog, rain, cold | A cold personality goes under personality. |
| `landscapes` | Land and water | Terrain, natural features and bodies of water | mountain, river bank, lake | Built spaces go under buildings_places. |
| `animals` | Animals | Wild and domestic animals, distinctive anatomy and behaviour | fox, wing, bark | Use meat_fish for food senses. |
| `pets` | Keeping pets | Companion animals as pets, their care and equipment | puppy, lead for a dog, vet visit | Animal names alone usually take animals. |
| `plants` | Plants and trees | Plants, trees, their parts and life cycles | oak, leaf, bloom | Food senses of crops belong to produce. |
| `farming` | Farms and food production | Farms, livestock, crops and production activities | barn, harvest, milk a cow | Home cultivation goes under garden. |
| `space` | Sky and space | Celestial bodies and everyday sky phenomena | moon, planet, eclipse | A forecast belongs to weather. |
| `environment` | Environment and resources | Pollution, energy, conservation and climate change | recycle, drought, renewable energy | Daily forecasts go under weather. |

### Leisure, sport and culture (`leisure`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `sports` | Sports and competitions | Sports, rules, teams, equipment and competitive results | goal, referee, win a match | Fitness drills go under exercise unless sport-specific. |
| `games` | Games and play | Toys, games, gambling and play | playing card, chess, roll dice | A competitive sport takes sports. |
| `outdoor_activities` | Outdoor activities | Outdoor pursuits and equipment | hike, camping tent, go fishing | Commercial catches alone are outside scope. |
| `music` | Music and dance | Listening, singing, playing instruments and dancing | guitar, melody, dance | Use events for general performance arrangements. |
| `reading` | Books and reading | Books, genres, stories and reading for pleasure | novel, comic, chapter | News reporting goes under news. |
| `screen_stage` | Film, TV and theatre | Screen and stage entertainment, production and audiences | movie, episode, stage play | A general social post goes under online_life. |
| `arts_crafts` | Art, crafts and photography | Visual arts, making things and taking pictures | paint a portrait, knit, photograph | Household maintenance goes under tools_repairs. |
| `events` | Shows and live events | Public performances, reservations, admission and audiences | concert, book a performer, front row | Personal milestones go under celebrations. |
| `celebrations` | Holidays and celebrations | Festivals, parties, customs and personal milestones | birthday, wedding, gift | Time off for travel goes under sightseeing. |

### Society and public life (`society`)

| Topic ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `paperwork` | Forms and official documents | Registration, personal records, permits and applications | ID card, fill in a form, certificate of birth | Use travel_documents for crossing a border. |
| `government` | Government and elections | Public institutions, leaders, voting and political activity | mayor, monarch, vote | Use law for judicial procedures. |
| `law` | Rights and the law | Legal rights, obligations, courts and legal decisions | court, sue, verdict | Use crime for the offence and police response. |
| `crime` | Crime and policing | Offences, policing, investigation and punishment | theft, arrest, prison | An ordinary loss is insufficient. |
| `community` | Community and social issues | Civic action, social conditions, migration and inclusion | volunteer, poverty, refugee | Private relationships go under relationships. |
| `beliefs` | Religion and beliefs | Worship, spiritual beliefs, practices and places of worship | pray, mosque, faith | A personal opinion alone is insufficient. |
| `conflict` | War and peace | Armed conflict, weapons, peace and their effects | bow as a weapon, arm troops, ceasefire | Personal arguments go under conversation when verbal. |

## Decisions to keep consistent across languages

These short glosses paraphrase senses in the local studio snapshot of 25 December 2026.
The assignments are proposed editorial examples. A dash means the sense was considered
and no topic selected. It says nothing about other labels.

| Language | Headword | Different meanings and their proposed topics |
|---|---|---|
| English | arm | limb → `body_parts` · chair part → `furniture` · branch of an organisation → — |
| English | goal | point scored → `sports` · frame with net → `sports` · personal aim → — |
| English | cold | low temperature → `weather` · unfriendly → `personality` · viral illness → `illness` |
| English | menu | list of dishes → `eating_out` · interface choices → `software` |
| French | vol | theft → `crime` · passenger flight → `air_travel` · general flight through air → — |
| German | Bank | bench → `furniture` · financial institution → `banking` |
| Italian | pesca | peach → `produce` · fishing activity → `outdoor_activities` · prize draw → `games` |
| Dutch | vorst | frost → `weather` · ruler → `government` |
| Polish | zamek | castle → `buildings_places` · lock → `household_items` · zip → `clothing` · firearm mechanism → `conflict` |
| Portuguese | manga | sleeve → `clothing` · mango → `produce` · Japanese comic → `reading` |
| Russian | лук | onion → `produce` · bow as a weapon → `conflict` · coordinated outfit → `clothing` |
| Spanish | carta | letter → `correspondence` · playing card → `games` · menu → `eating_out` |
| Ukrainian | рука | limb → `body_parts` · influence → — · handwriting → — |
| Ukrainian | ключ | lock key → `household_items` · spanner → `tools_repairs` · key to a solution → — |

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

## How to evaluate the design

1. Prioritise these 15 concrete topics for review — `body_parts`, `illness`, `furniture`, `clothing`, `produce`,
   `drinks`, `eating_out`, `public_transport`, `air_travel`, `jobs`, `colours`, `weather`,
   `animals`, `sports` and `games`. Use the full list as the candidate vocabulary during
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
