"""Small built-in wordlist: everyday English plus AV, home and room vocabulary.

Deliberately small. A word that is not here is only flagged when it is one edit away from a
word that is, or when it is in COMMON_TYPOS, so unknown proper names are left alone.
Programmers add words with the ``dictionary`` / ``dictionary_file`` preferences.
"""

_WORDS = """
a about above access accent acoustic active add air alarm alert all alley amp amplifier and
angle apple area arm armed art attic audio auto away back backyard balcony bar barn basement
bath bathroom bay beach bed bedroom bedside beverage bike billiards blackout blackouts
blind blinds blu bluray boat boiler booth bottom box bridge brightness button cabana cabinet
cable calendar camera cameras car carport cd ceiling cellar center central chandelier channel
charger chill cinema cleaning climate clock close closed closet cold color comfort command
conference console control controller cool cooling corner cottage court courtyard cove
craft crawl current custom dark day deck default den device dim dimmer dining disarmed
display district dock door doorbell down downstairs drive driveway dryer east eat eco
elevator energy ensuite entertainment entry equipment estate evening exercise exhaust exit
exterior fan family fire fireplace first fitness floor flood focus foyer front fountain
fridge full furnace game garage garden gate gateway general generator glass global golf
great ground group guest gym half hall hallway hatch heat heater heating high holiday home
host hot hour house humidity hvac ice idle in indoor info input intercom interior iron
irrigation island jacuzzi kennel key kids kitchen koi lake lamp landing landscape laundry
lawn left level library lift light lighting lights line living loft lounge low lower
lock locked lunch machine maid maids main manual master mat mechanical media mini mirror
mode monitor morning motor motion movie multi music mute night north nursery office off
on open opened outdoor outlet outside oven overview pad pantry party patio pavilion pergola
pet phone pier pizza play player playing playroom pocket pond pool porch powder power
preset pro projector pump quiet radiant radio rack rear receiver recessed record
recreation relax relay remote reset resting restroom right ring rink roof room rooms rotunda
rug run running sat satellite sauna scene scenes screen screens sea season second secondary
security sensor server service services set setpoint setting settings shade shades shared
shed shop shower side sitting skylight sleep sleeping small smart snack solar sound source
south spa speaker speakers sports spot stairs stairway standby start state status steam
stereo stop storage store storm streaming street studio study suite summer sun sunroom
sunset surround swim switch system table tank tea television temp temperature tennis terrace
the theater theatre thermostat tile time timer toilet top tower trash tree trigger trunk tv
unlocked up upper upstairs utility vacation valve vault vent video view villa volume wake
walk wall wardrobe warm washer water west wet whole window windows wine wing winter wireless
wood work workshop yard yoga zone zones
all alarm away bar bed been bell between big both by can clear close come day down each
easy end every few find first for from get go good had has have her here him his how if
into is it its just keep last left less let like little long look made make many may more
most much must my near new next no not now number of off old once one only or other our out
over own part per place please plus public put read ready right same see select send she
should show shut since so some start still such take than that their them then there these
they this those through to too under until up use very want was way we well were what when
where which while who will with without would yes you your
apple tv directv sonos lutron savant kaleidescape music movies movie radio tuner cable
sat dvr streaming netflix hulu roku xbox playstation game console ps nintendo
mute unmute play pause previous skip shuffle repeat favorites favorite guide menu
all-off alloff off on reboot reboots reboot restart shutdown wake sleep
heat cool auto fan mode setpoint point current set hold schedule vacation away home
scenes scene good morning night evening goodnight welcome leaving arrive arriving
entertain dinner breakfast cleaning lunch
""".split()

WORDS = frozenset(w.lower() for w in _WORDS)

# Misspellings that are certain enough to rank as wrong (P1) rather than "check this" (P2).
COMMON_TYPOS = {
    "recieve": "receive", "bathrom": "bathroom", "bathroon": "bathroom", "bedrom": "bedroom",
    "bedroon": "bedroom", "beadroom": "bedroom", "liberary": "library", "libary": "library",
    "garge": "garage", "garadge": "garage", "entrence": "entrance", "entrace": "entrance",
    "kichen": "kitchen", "kitchn": "kitchen", "kitcen": "kitchen", "closit": "closet",
    "laundy": "laundry", "laudry": "laundry", "tempature": "temperature",
    "temprature": "temperature", "thermastat": "thermostat", "thermostate": "thermostat",
    "securtiy": "security", "secuirty": "security", "cammera": "camera", "camra": "camera",
    "dinning": "dining", "offcie": "office", "ofice": "office", "basment": "basement",
    "baseent": "basement", "gaurd": "guard", "gues": "guest", "guset": "guest",
    "lightning": "lighting", "mastr": "master", "masterr": "master", "thater": "theater",
    "theatr": "theater", "pationn": "patio", "poool": "pool", "audoi": "audio",
    "vidoe": "video", "lounage": "lounge", "loung": "lounge", "familly": "family",
    "familiy": "family", "guestt": "guest", "sittting": "sitting", "intercomm": "intercom",
}
