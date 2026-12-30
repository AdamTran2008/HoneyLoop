"""Every token in Bee Swarm Simulator that can lie on the ground: name -> (wiki picture, where from).

Names and sources are facts from the Bee Swarm Simulator Wiki (CC BY-SA). The pictures are the
game's own art, so art.py downloads them for training on your PC and they are never committed."""

ABILITY = {
    # Normal bees
    "Red Bomb": ("Red_Bomb_Token.png", "Bomber/red bees"), "Blue Bomb": ("Blue_Bomb_Token.png", "blue bees"),
    "Buzz Bomb": ("Buzz_Bomb_Token.png", "Bomber Bee"), "Red Bomb+": ("Red_Bomb+_Token.png", "red bees"),
    "Blue Bomb+": ("Blue_Bomb+_Token.png", "blue bees"), "Buzz Bomb+": ("Buzz_Bomb+_Token.png", "white bees"),
    "Red Boost": ("Red_Boost_Token.png", "red bees"), "Blue Boost": ("Blue_Boost_Token.png", "blue bees"),
    "White Boost": ("White_Boost_Token.png", "white bees"), "Haste": ("Haste_Token.png", "Hasty Bee and others"),
    "Honey Gift": ("Honey_Token.png", "Honey Bee and others"), "Focus": ("Focus_Token.png", "Looker Bee and others"),
    "Token Link": ("Token_Link_Token.png", "Music, Rage, Exhausted, Shocked Bee"),
    "Honey Mark": ("Honey_Mark_Token.png", "Honey Bee and others"), "Pollen Mark": ("Pollen_Mark_Token.png", "Carpenter Bee and others"),
    "Rage": ("Rage_Token.png", "Rage, Demon Bee and others"), "Baby Love": ("Baby_Love_Token.png", "Baby Bee"),
    "Melody": ("Melody.png", "Music Bee"), "Inspire": ("Inspire_Token.png", "gifted bees"),
    # Mythic bees
    "Inflate Balloons": ("Inflate_Balloon_Token.png", "Buoyant Bee"), "Surprise Party": ("Surprise_Party_Token.png", "gifted Buoyant Bee"),
    "Fuzz Bombs": ("Fuzz_Bombs_Token.png", "Fuzzy Bee"), "Pollen Haze": ("Pollen_Haze_Token.png", "gifted Fuzzy Bee"),
    "Target Practice": ("Target_Pratice_Token.png", "Precise Bee"), "Inferno": ("Inferno_Token.png", "Spicy Bee"),
    "Flame Fuel": ("Flame_Fuel_Token.png", "gifted Spicy Bee"), "Summon Frog": ("Summon_Frog_Token.png", "Tadpole Bee"),
    "Triangulate": ("Triangulate_Token.png", "Vector Bee"), "Mark Surge": ("Mark_Surge_Token.png", "gifted Vector Bee"),
    # Event bees
    "Bear Morph": ("Bear_Bee_Morphs.png", "Bear Bee"), "Red Pulse": ("Red_Pulse_Token.png", "Crimson Bee"),
    "Blue Pulse": ("Blue_Pulse_Token.png", "Cobalt Bee"), "Red Bomb Sync": ("Red_Bomb_Sync_Token.png", "Crimson Bee"),
    "Blue Bomb Sync": ("Blue_Bomb_Sync_Token.png", "Cobalt Bee"), "Festive Gift": ("Festive_Gift_Token.png", "Festive Bee"),
    "Festive Blessing": ("Festive_Blessing_Token.png", "Festive Gift, honey wreaths"), "Beesmas Cheer": ("Beesmas_Cheer_Token.png", "Festive Gift"),
    "Glob": ("Glob_Token.png", "Gummy Bee"), "Gumdrop Barrage": ("Gumdrop_Barrage_Token.png", "Gummy Bee"),
    "Beamstorm": ("Beamstorm_Token.png", "Photon Bee"), "Puppy Love": ("Puppy_Love_Token.png", "Puppy Bee"),
    "Fetch": ("Fetch_Token.png", "Puppy Bee"), "Scratch": ("Scratch_Token.png", "Tabby Bee"),
    "Tabby Love": ("Tabby_Love_Token.png", "Tabby Bee"), "Impale": ("Impale_Token.png", "Vicious Bee"),
    "Rain Cloud": ("Rain_Cloud_Token.png", "Windy Bee"), "Tornado": ("Tornado_Token.png", "Windy Bee"),
    "Glitch": ("Glitch_Token.png", "Digital Bee"), "Map Corruption": ("Map_Corruption_Token.png", "gifted Digital Bee"),
    "Mind Hack": ("Mind_Hack_Token.png", "Digital Bee"), "Smile": ("Smile_Token.png", "Digital Bee"),
    # Beequips
    "Snowglobe Shake": ("Snowglobe_Shake_Token.png", "Snowglobe beequip"), "Festive Mark": ("Festive_Mark_Token.png", "Festive Wreath beequip"),
}

# Items lie on a teal coin. One picture each; the source is the group they belong to.
ITEM_GROUPS = {
    "treats": """Treat.png Sunflower_Seed.png Strawberry.png Pineapple.png Blueberry.png Bitterberry.png Neonberry.png
        Gingerbread_Bear.png Atomic_Treat.png Star_Treat.png Moon_Charm.png""",
    "boosts and materials": """Gumdrops.png Coconut.png Stinger.png Micro-Converter.png Honeysuckle.png Whirligig.png
        Jelly_Beans.png Red_Extract.png Blue_Extract.png Glitter.png Glue.png Oil.png Enzymes.png Tropical_Drink.png
        Purple_Potion.png Super_Smoothie.png Magic_Bean.png Festive_Bean.png Cloud_Vial.png Night_bell.png
        Box-O-Frogs.png Marshmallow_Bee.png Field_Dice.png Smooth_Dice.png Loaded_Dice.png Bloom_Shaker.png
        Spirit_Petal.png Turpentine.png Snowflake.png Present.png""",
    "tickets and passes": "Ticket.png Ant_Pass.png Robo_Pass.png Cog.png Translator.png",
    "eggs and jelly": """Royal_Jelly.png Star_Jelly.png Basic_Egg.png Silver_Egg.png Gold_Egg.png Diamond_Egg.png
        Mythic_Egg.png Gifted_Silver_Egg.png Gifted_Gold_Egg.png Gifted_Diamond_Egg.png Gifted_Mythic_Egg.png
        Star_Egg.png Plastic_Egg.png Choose-A-Mythic_Egg.png""",
    "drives": "White_Drive.png Red_Drive.png Blue_Drive.png Glitched_Drive.png Broken_Drive.png",
    "vials": """Comforting_Vial.png Invigorating_Vial.png Motivating_Vial.png Refreshing_Vial.png Satisfying_Vial.png
        Nectar_Shower_Vial.png""",
    "balloons and wax": """Pink_Balloon.png Red_Balloon.png White_Balloon.png Black_Balloon.png Soft_Wax.png Hard_Wax.png
        Caustic_Wax.png Swirled_Wax.png Debug_Wax.png""",
    "planters": """Paper_Planter.png Ticket_Planter.png Festive_Planter.png Sticker_Planter.png Plastic_Planter.png
        Candy_Planter.png Tacky_Planter.png Pesticide_Planter.png Blue_Clay_Planter.png Red_Clay_Planter.png
        Heat-Treated_Planter.png Hydroponic_Planter.png Petal_Planter.png The_Planter_Of_Plenty.png""",
}
ITEM = {f[:-4].replace("_", " ").title(): (f, group)
        for group, files in ITEM_GROUPS.items() for f in files.split()}

# Orange coins (beequips) and pink petal coins (stickers) show one of very many pictures.
# The detector only needs the coin, so a sample of each is enough.
BEEQUIP = {f[:-4].replace("_", " "): (f, "beequip drops") for f in """Bang_Snap.png Smiley_Sticker.png Bottle_Cap.png
    Beret.png Lei.png Toy_Drum.png Whistle.png Reindeer_Antlers.png Pink_Shades.png Paper_Angel.png Paperclip.png
    Bead_Lizard.png Toy_Horn.png Kazoo.png Charm_Bracelet.png Demon_Talisman.png""".split()}
STICKER = {f[:-4].replace("_", " "): (f, "sticker drops") for f in """Hivesticker_standing_bean_bug.png
    Hivesticker_flying_festive_bee.png Hivesticker_party_robo_bear.png Hivesticker_robot_head.png
    Hivesticker_spore_covered_puffshroom.png Hivesticker_petal_wand.png""".split()}

KINDS = {"ability": ABILITY, "item": ITEM, "beequip": BEEQUIP, "sticker": STICKER}
