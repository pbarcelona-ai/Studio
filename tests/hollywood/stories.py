"""Test inputs for the Hollywood evaluation (full_test.txt): original stories in every Step 01 format.

python tests/hollywood/stories.py   ->  tests/hollywood/inputs/*.txt|.trelby|.fdx|.pdf
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import screenplay_export as sx  # noqa: E402

OUT = Path(__file__).resolve().parent / "inputs"

# ---------------------------------------------------------------------------------------------------------- one-liners
ONE_LINERS = {
    "ol_lighthouse": "A lonely lighthouse keeper races up the spiral stairs in a storm to relight the lamp before a fishing boat hits the rocks.",
    "ol_robot_garden": "A rusty garden robot defends the last sunflower on a rooftop from a flock of hungry crows at sunset.",
    "ol_heist": "Two rival thieves crack the same museum vault at midnight and must escape together when the alarms go off.",
    "ol_snow_fox": "A young girl follows a glowing white fox through a snowy forest and finds her missing grandfather by a frozen lake.",
}

# ---------------------------------------------------------------------------------------------------------- small prose
SMALL_TXT = """The Clockmaker's Apprentice

Chapter 1

Rain hammered the cobblestones of Ashford Lane as MILO, a thin fourteen-year-old with a mop of copper hair and an oversized brown apron, swept the floor of Hartwell's Clock Shop. Hundreds of clocks ticked on the walls, each a little out of step with the others.

Old ELIAS HARTWELL, seventy, white beard, round brass spectacles, a green velvet waistcoat, hunched over his workbench under a single green-shaded lamp. He held up a tiny golden gear.

"Every clock in this shop is wrong, Milo," Elias said. "Do you know why?"

"Because you never wind them on Sundays?" Milo asked.

Elias laughed, a dry crackle. "Because time doesn't want to be caught. Tonight I will show you the one clock that is right."

Chapter 2

At midnight Elias led Milo down a narrow stone staircase into the cellar. In the center stood a tall clock of black walnut, its face made of moonstone, its pendulum still.

"My grandfather built it," Elias whispered. "It has not moved in sixty years. When it starts again, the town will remember what it has forgotten."

Milo touched the pendulum. It was warm.

Suddenly the shop bell rang upstairs. Heavy boots crossed the floor. A tall woman in a long grey coat and a black bowler hat, MADAME VOSS, appeared on the stairs holding a lantern.

"Hand me the moonstone clock, Hartwell," she said coldly. "The council wants it melted down."

Chapter 3

Elias stepped in front of the clock. "Then the council will have to wait."

Milo saw the tiny golden gear still in Elias's hand. He grabbed it, slipped behind the clock, and pressed the gear into the empty slot in the movement.

The pendulum swung. A deep chime rolled through the cellar like thunder. Light poured out of the moonstone face and filled the room with silver.

Madame Voss dropped her lantern. Her cold face softened. "My mother," she whispered. "I had forgotten her voice."

All over Ashford, the clocks fell into step and chimed together.

Chapter 4

Morning sun streamed through the shop windows. Every clock on the wall ticked in perfect time. Madame Voss sat at the workbench drinking tea, her bowler hat on her knee.

Elias placed his brass spectacles on Milo's nose.

"The shop is yours now, apprentice," he said. "Keep it wrong. Just enough."

Milo smiled and wound the first clock.
"""

SMALL_PDF_TITLE = "The Paper Kite"
SMALL_PDF = """The Paper Kite

Chapter 1

On a windy hill above a fishing village lived AIKO, an eight-year-old girl with short black hair, a yellow raincoat and red boots. Every afternoon she flew a paper kite shaped like a blue whale that her late mother had painted.

Her father, KENJI, a quiet fisherman of forty with a grey wool cap and a weathered face, watched from the doorway of their small white cottage.

"Not too high today, Aiko," he called. "The storm is coming in from the sea."

"Whales like storms," Aiko answered, and she let out more string.

Chapter 2

A gust tore the string from her hands. The blue whale kite soared over the cliffs and out toward the harbor. Aiko ran down the steep path past the drying nets and the red lighthouse.

At the harbor, old fisherwoman HANA, seventy, with a long silver braid and a patched orange oilskin, was tying her boat.

"My kite!" Aiko cried. "It's going to the island!"

Hana looked at the black clouds and then at the girl's face. "Get in, little one. We will be quick."

Chapter 3

The small wooden boat climbed the grey waves. Rain began to fall. On the rocky island the kite was caught in a twisted pine tree, flapping like a living whale.

Aiko climbed the tree while Hana held the boat steady. Lightning flashed. Aiko freed the kite and clutched it to her chest.

From the cliffs, Kenji saw the boat in the storm and ran down to the harbor shouting her name.

Chapter 4

The boat bumped against the dock. Kenji pulled Aiko into his arms. "Never again," he said, his voice shaking.

Aiko held up the torn kite. "Mom's whale came home, Dad."

Kenji looked at the painted whale for a long moment. Then he laughed through his tears. That evening the three of them mended the kite together by the fire, and Hana told stories of real whales she had seen when she was young.
"""


def dlg(who, text, note=""):
    e = {"type": "dialogue", "character": who, "text": text}
    if note:
        e["note"] = note
    return e


def act(text):
    return {"type": "action", "text": text}


SMALL_TRELBY_TITLE = "Last Train to Juniper"
SMALL_TRELBY = [
    {"heading": "EXT. JUNIPER STATION PLATFORM - NIGHT", "elements": [
        act("A deserted desert railway platform lit by one buzzing sodium lamp. Dust blows across the tracks. ROSA DELGADO (30s, dark curly hair, red denim jacket, silver locket) sits on a battered suitcase checking a pocket watch."),
        act("An old STATIONMASTER, GUS (60s, walrus moustache, navy uniform with brass buttons), shuffles out of the ticket office holding a lantern."),
        dlg("GUS", "Last train came through an hour ago, miss."),
        dlg("ROSA", "The schedule says midnight."),
        dlg("GUS", "Schedule's been wrong since nineteen fifty-two.", "chuckling"),
    ]},
    {"heading": "INT. TICKET OFFICE - NIGHT", "elements": [
        act("A cramped wooden office with a pot-bellied stove and a wall of faded train posters. Gus pours two cups of black coffee."),
        dlg("ROSA", "My brother wrote me from here. He said to wait for the midnight train."),
        act("Gus freezes. He looks at the silver locket around her neck."),
        dlg("GUS", "Your brother. Tall fellow? Played the harmonica?"),
        dlg("ROSA", "You knew Teo?"),
    ]},
    {"heading": "EXT. JUNIPER STATION PLATFORM - NIGHT", "elements": [
        act("A distant whistle. A single headlight cuts through the dark. An old steam train glides in without a sound, its carriages glowing warm amber."),
        act("TEO DELGADO (20s, lanky, harmonica in his shirt pocket, grey flat cap) steps down from the last carriage, smiling."),
        dlg("TEO", "You came, Rosie."),
        dlg("ROSA", "Ten years, Teo. Ten years.", "crying"),
    ]},
    {"heading": "EXT. JUNIPER STATION PLATFORM - DAWN", "elements": [
        act("Pink dawn light. The train is gone. Rosa stands alone holding a harmonica. Gus puts a hand on her shoulder."),
        dlg("GUS", "He comes back once a year. For the ones who wait."),
        act("Rosa lifts the harmonica to her lips and plays a soft, broken melody as the sun rises over the mesa."),
    ]},
]

SMALL_FDX_TITLE = "The Beekeeper's Daughter"
SMALL_FDX = [
    {"heading": "EXT. HILLSIDE APIARY - DAY", "elements": [
        act("Rows of white wooden beehives on a sunny lavender hillside. NORA (16, freckles, long blond braid, white beekeeping veil pushed back, green overalls) lifts a honeycomb frame dripping gold."),
        act("Her father WALTER (50s, broad, grey stubble, white beekeeping suit) coughs heavily and leans on a hive."),
        dlg("NORA", "Dad, sit down. I can finish the harvest."),
        dlg("WALTER", "The bees know my hands, Nora. Not yours. Not yet."),
    ]},
    {"heading": "INT. FARMHOUSE KITCHEN - NIGHT", "elements": [
        act("A warm kitchen with copper pots and jars of amber honey on every shelf. A letter from the bank lies open on the table. Nora reads it under an oil lamp."),
        dlg("NORA", "They'll take the farm in thirty days."),
        dlg("WALTER", "Then we sell the honey at the county fair. All of it.", "firmly"),
    ]},
    {"heading": "EXT. COUNTY FAIR - DAY", "elements": [
        act("A bustling county fair with striped tents, a Ferris wheel and crowds. Nora stands at a small honey stall alone. A rival seller, MR. PIKE (40s, slick black hair, checkered suit), sneers from a giant stall across the way."),
        dlg("MR. PIKE", "Nobody buys honey from a child, girl."),
        act("A swarm of bees appears over the fair, circles once, and settles calmly on Nora's stall sign. The crowd gasps and gathers."),
        dlg("NORA", "They know my hands now.", "smiling"),
    ]},
    {"heading": "EXT. HILLSIDE APIARY - SUNSET", "elements": [
        act("Golden sunset. Nora and Walter sit between the hives, an empty cash box and a paid bank receipt between them. Bees drift lazily in the light."),
        dlg("WALTER", "Your mother would be proud."),
        dlg("NORA", "She'd say the bees did all the work."),
        act("They laugh as the sun sinks behind the hill."),
    ]},
]

# ---------------------------------------------------------------------------------------------------------- large prose (feature)
LARGE_TXT = """The Salt Road

Chapter 1: The Village at the Edge of the Map

In the dry country of Kesh, where the desert met the white salt flats, the village of Amra lived on its wells. MARA SOL was twenty-four, sun-browned, with a shaved head under a blue cotton wrap, a scar across her left eyebrow and a brass compass always hanging from her belt. She was the village well-keeper, as her father had been.

Her father, ODEN SOL, sixty, blind now, with a long grey beard and a carved wooden staff, sat each morning by the great stone well and listened to the water.

"It is lower again," he said one morning. "I can hear the bottom."

Mara lowered her rope. The bucket came up half full of mud. Around the well the villagers gathered in silence: the baker JUNO, round and loud in a flour-dusted apron; the boy PIP, ten, barefoot, with a pet lizard on his shoulder; and the elder COUNCILWOMAN RHEA, tall and severe in a black shawl.

"The wells are dying," Rhea announced. "In one month Amra will be dust."

Chapter 2: The Map in the Wall

That night a storm of dry wind cracked the old plaster of Oden's house. Behind it Mara found a leather map painted with a road of white dots across the salt flats to a place marked with a blue circle: the Lake of Glass.

"Your grandmother's map," Oden whispered, running his fingers over it. "She said the water under the salt goes back to the lake. If the lake gate is closed, our wells die. Someone has closed it."

"Then I will open it," Mara said.

"No one crosses the Salt Road and comes back," said Rhea from the doorway. She had been listening.

"Then I will be the first."

Chapter 3: The Caravan

Mara set out at dawn with a camel named Dusty, two skins of water and the brass compass. Pip hid in the baggage and was discovered at noon, grinning, his lizard on his head.

"I can find water better than any grown-up," he said. "Lizards know."

At the first oasis, a ring of dead palms, they met TAVI ROOK, a trader in his thirties with a red silk coat, gold teeth and a laugh like a cracked bell, leading three mules loaded with glass bottles.

"Going to the Lake of Glass?" Tavi laughed. "So am I. The lake is drying, and the people who hold the gate sell water by the bottle. Very good business."

Mara's hand tightened on her compass. "Who holds the gate?"

"The Iron Abbey," Tavi said. "And the Abbess does not share."

Chapter 4: The Salt Storm

On the fifth day a white wall rose on the horizon: a salt storm. The wind screamed. Salt cut their faces like sand made of glass. Mara tied the camel, the mules, Pip and Tavi together with one long rope and led them by the compass alone.

Pip's lizard leapt from his shoulder and ran toward a black rock. Pip followed and fell into a hidden hollow. Mara pulled him out by the wrist. In the hollow they found a tiny spring of clear water.

"I told you," Pip gasped. "Lizards know."

That night, under a sky of hard stars, Tavi told them he had once been a monk at the Iron Abbey. He had left when the Abbess closed the gate.

Chapter 5: The Iron Abbey

The Abbey rose from the salt like a black tooth: towers of rusted iron and dark stone, and below it a great iron sluice gate holding back the turquoise Lake of Glass. Monks in grey robes guarded the gate. At its top stood the ABBESS SERAPHINE, fifty, pale, with silver hair cut short and a chain of iron keys across her white robe.

"Water is a gift," Seraphine said when Mara asked to open the gate. "Gifts are given to those who deserve them. Amra never paid."

"Amra never knew it had to," Mara answered.

Seraphine had them locked in a cell.

Chapter 6: The Monk's Return

At midnight Tavi picked the cell lock with a bent hairpin. "I still remember the tunnels," he whispered. Through flooded passages under the abbey they reached the gate machinery: enormous gears of iron and bronze, turned by a wheel no single person could move.

Mara, Pip and Tavi pushed together. The wheel did not move. Then Pip's lizard crawled into a small hole in the gears and pulled out a rusted iron pin. The wheel shuddered and began to turn.

Alarm bells rang through the abbey.

Chapter 7: The Gate

Seraphine reached the gate room as the sluice began to lift. Water roared below. She held out her chain of keys.

"If you open it fully, the lake will drain in a year," she said. "I closed it to save the lake, not to rob you."

Mara stopped. She looked at the water and at her compass. "Then we share it," she said. "Half open. Forever. Amra and the abbey both."

Seraphine was silent for a long moment. Then she placed one iron key into Mara's palm. Together they set the gate at half.

Chapter 8: The Return

Eleven days later, Mara, Pip, Tavi and Dusty the camel walked into Amra at sunset. The villagers stood around the great well. Oden sat beside it with his hand on the stone.

"Listen," he said.

Deep under the ground came a low rush, like a breath. Mara lowered the rope. The bucket came up full of clear, cold water. Juno the baker shrieked with joy. Councilwoman Rhea wept openly.

Pip let his lizard drink first.

That night the whole village danced around the well under the stars, and Mara hung the iron key beside her father's door, where everyone could see it.
"""

LARGE_FDX_TITLE = "Starlight Diner"


def _large_fdx() -> list[dict]:
    S = []
    S.append({"heading": "EXT. STARLIGHT DINER - NIGHT", "elements": [
        act("A chrome 1950s diner glowing pink and teal on an empty desert highway under a sky full of stars. A neon sign buzzes: STARLIGHT DINER - OPEN 24 HOURS."),
        act("JUNE BAKER (30s, waitress, platinum bob, mint-green uniform, name tag) flips the sign and stares at the sky."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - NIGHT", "elements": [
        act("Red vinyl booths, a long counter, a jukebox glowing in the corner. The cook, SAL (60s, bald, tattoos of anchors, white T-shirt), scrapes the grill."),
        dlg("SAL", "Nobody's coming tonight, June. Go home."),
        dlg("JUNE", "Somebody always comes, Sal."),
        act("The lights flicker. The jukebox starts playing on its own."),
    ]})
    S.append({"heading": "EXT. DESERT HIGHWAY - NIGHT", "elements": [
        act("A silver, egg-shaped craft drifts down silently and lands in the dust beside the diner parking lot. Its hatch opens with a sigh."),
        act("A small figure steps out: ZIB, an alien child the size of a ten-year-old, with lavender skin, huge black eyes, and a too-big orange space suit with a cracked helmet under one arm."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - NIGHT", "elements": [
        act("The door bell jingles. Zib walks in, leaving glowing footprints. Sal drops his spatula."),
        dlg("ZIB", "Hello. Is this a place where food happens?", "carefully"),
        dlg("JUNE", "Honey, this is the best place where food happens for two hundred miles."),
        act("June guides Zib to a booth and hands over a laminated menu. Zib turns it upside down."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - KITCHEN - NIGHT", "elements": [
        act("Sal peeks through the order window, sweating, holding a cast-iron pan like a weapon."),
        dlg("SAL", "That's a Martian, June. A real live Martian."),
        dlg("JUNE", "Then make the Martian a cheeseburger, Sal."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - NIGHT", "elements": [
        act("Zib takes a giant bite of a cheeseburger. The whole diner glows pink for a moment. Zib laughs, a sound like wind chimes."),
        dlg("ZIB", "My mother said Earth was dangerous. My mother never had a cheeseburger."),
        dlg("JUNE", "Where is your mother, sweetheart?"),
        act("Zib's eyes dim. The cracked helmet sits on the table between them."),
        dlg("ZIB", "Up there. Our ship broke. I fell down in the little boat."),
    ]})
    S.append({"heading": "EXT. STARLIGHT DINER PARKING LOT - NIGHT", "elements": [
        act("Headlights. A black government sedan skids into the lot. AGENT CROSS (40s, black suit, sunglasses at night, earpiece) steps out with a flashlight and a radio."),
        dlg("AGENT CROSS", "Unidentified craft secured. Searching the premises."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - NIGHT", "elements": [
        act("June pulls Zib behind the counter and throws a dish towel over the glowing footprints. Agent Cross enters."),
        dlg("AGENT CROSS", "Ma'am. Have you seen anything unusual tonight?"),
        dlg("JUNE", "Only you, sugar. Coffee?"),
        act("Behind the counter, Zib's lizard-like tail sticks out. Sal quickly sets a pie on top of it."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - NIGHT - LATER", "elements": [
        act("Agent Cross sits at the counter eating pie, slowly. June refills his coffee for the fourth time."),
        dlg("AGENT CROSS", "My daughter believes in aliens. I tell her there's no such thing."),
        dlg("JUNE", "Maybe she knows something you don't."),
        act("The jukebox switches songs on its own. Cross looks at it. Then at June."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - STOREROOM - NIGHT", "elements": [
        act("Shelves of canned beans and ketchup. Zib hides in a flour sack, eyes peeking out. Sal crouches beside the sack."),
        dlg("SAL", "Your folks. Can you call them?"),
        dlg("ZIB", "The helmet can call. But it is broken."),
        act("Sal looks at the cracked helmet. Then at the old jukebox wires through the door."),
        dlg("SAL", "I fixed radios in the navy, kid. Let's see."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - NIGHT", "elements": [
        act("Agent Cross stands, puts money on the counter, and walks toward the storeroom door. June steps in front of him."),
        dlg("AGENT CROSS", "Step aside, ma'am."),
        dlg("JUNE", "That's a child back there. A lost child."),
        act("Cross hesitates, his hand on the door."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - STOREROOM - NIGHT", "elements": [
        act("Cross opens the door. Sal and Zib sit on the floor, the helmet wired to the jukebox with a tangle of cables. Zib looks up, terrified."),
        dlg("ZIB", "Please. I just want my mother."),
        act("Cross slowly takes off his sunglasses. His eyes are wet."),
        dlg("AGENT CROSS", "What do you need?"),
    ]})
    S.append({"heading": "EXT. STARLIGHT DINER ROOF - NIGHT", "elements": [
        act("June, Sal, Cross and Zib on the diner roof. The jukebox speaker is tied to the neon sign. Cross holds his car battery cables to the wires."),
        dlg("SAL", "On three. One. Two. Three!"),
        act("The neon sign blazes white. The STARLIGHT letters pulse in a strange rhythm into the sky."),
    ]})
    S.append({"heading": "EXT. DESERT SKY - NIGHT", "elements": [
        act("Far above, a vast mother ship the shape of a glowing seashell turns slowly toward Earth."),
    ]})
    S.append({"heading": "EXT. STARLIGHT DINER PARKING LOT - NIGHT", "elements": [
        act("A beam of soft lavender light descends. A tall lavender figure, ZIB'S MOTHER, glides down in a flowing silver robe."),
        act("Zib runs into her arms. They glow together."),
        dlg("ZIB", "Mother! They gave me a cheeseburger!"),
        dlg("ZIB'S MOTHER", "Then we owe them everything.", "warmly"),
    ]})
    S.append({"heading": "EXT. STARLIGHT DINER PARKING LOT - NIGHT - CONTINUOUS", "elements": [
        act("Zib's mother touches June's forehead. A tiny star of light settles into June's palm."),
        dlg("ZIB'S MOTHER", "Whenever you need us, turn on your sign."),
        act("Zib waves from the beam as they rise. The light fades. The desert is silent."),
    ]})
    S.append({"heading": "INT. STARLIGHT DINER - DAWN", "elements": [
        act("Sunrise through the windows. Cross, June and Sal sit at the counter with three coffees. Cross's radio crackles. He switches it off."),
        dlg("AGENT CROSS", "Report says the craft was a weather balloon."),
        dlg("SAL", "Big balloon."),
        dlg("AGENT CROSS", "My daughter's going to love this weather balloon.", "smiling"),
    ]})
    S.append({"heading": "EXT. STARLIGHT DINER - DAY", "elements": [
        act("Morning. June flips the sign. The little star of light still glows in her palm. She smiles up at a clear blue sky."),
        dlg("JUNE", "Somebody always comes."),
    ]})
    return S


LARGE_FDX = _large_fdx()


def prose_pdf(title: str, text: str) -> bytes:
    """A prose PDF (a short book, not a screenplay), using the Studio's own tiny PDF writer."""
    import textwrap
    lines: list[tuple[float, str, str]] = []
    for para in text.split("\n"):
        para = para.strip()
        if not para:
            lines.append((0, "", ""))
            continue
        for ln in textwrap.wrap(para, 60) or [""]:
            lines.append((1.5, ln, "action"))
    return sx.make_pdf(_pdf_pages(sx.paginate(lines)))


def _pdf_pages(pages):
    """paginate() gives (left inch, text, kind); make_pdf wants (x, y, text, bold) per line."""
    out = []
    for pg in pages:
        rows = [(x, 1.0 + i / 6, t, False) for i, (x, t, _k) in enumerate(pg) if t]   # y: inches from the top
        out.append(rows)
    return out


def write_all() -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    for name, line in ONE_LINERS.items():
        p = OUT / f"{name}.txt"
        p.write_text(line + "\n", encoding="utf-8")
        made.append(p)
    p = OUT / "small_clockmaker.txt"
    p.write_text(SMALL_TXT, encoding="utf-8")
    made.append(p)
    p = OUT / "small_paper_kite.pdf"
    p.write_bytes(prose_pdf(SMALL_PDF_TITLE, SMALL_PDF))
    made.append(p)
    p = OUT / "small_juniper.trelby"
    p.write_text(sx.to_trelby(SMALL_TRELBY_TITLE, SMALL_TRELBY, credit="Written by the Hollywood test"), encoding="utf-8")
    made.append(p)
    p = OUT / "small_beekeeper.fdx"
    p.write_text(sx.to_fdx(SMALL_FDX_TITLE, SMALL_FDX), encoding="utf-8")
    made.append(p)
    p = OUT / "large_salt_road.txt"
    p.write_text(LARGE_TXT, encoding="utf-8")
    made.append(p)
    p = OUT / "large_starlight_diner.fdx"
    p.write_text(sx.to_fdx(LARGE_FDX_TITLE, LARGE_FDX), encoding="utf-8")
    made.append(p)
    return made


if __name__ == "__main__":
    for p in write_all():
        print(p.name, p.stat().st_size)
