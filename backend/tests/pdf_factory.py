"""Build small but real PDFs for tests, without extra dependencies."""
import textwrap


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[str | None], title: str | None = None, author: str | None = None) -> bytes:
    """One entry per page. None (or "") makes a page with no text, like a scanned image."""
    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)

    catalog = add(b"")  # placeholder, filled in below
    pages_obj = add(b"")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids = []
    for text in pages:
        ops = []
        if text:
            ops.append("BT /F1 10 Tf 13 TL 50 750 Td")
            for paragraph in text.split("\n"):
                for line in textwrap.wrap(paragraph, 95) or [""]:
                    ops.append(f"({_escape(line)}) Tj T*")
            ops.append("ET")
        stream = "\n".join(ops).encode("latin-1", "replace")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(add(
            b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
            b"/Resources << /Font << /F1 %d 0 R >> >> >>" % (pages_obj, content, font)
        ))

    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj
    kids = " ".join(f"{i} 0 R" for i in page_ids).encode()
    objects[pages_obj - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids))

    info = None
    if title or author:
        fields = []
        if title:
            fields.append(f"/Title ({_escape(title)})")
        if author:
            fields.append(f"/Author ({_escape(author)})")
        info = add(("<< " + " ".join(fields) + " >>").encode("latin-1"))

    out = b"%PDF-1.4\n"
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    trailer = b"<< /Size %d /Root %d 0 R" % (len(objects) + 1, catalog)
    if info:
        trailer += b" /Info %d 0 R" % info
    out += b"trailer\n" + trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % xref
    return out


# ---------------------------------------------------------------------------
# A 30-page Earth science study guide with three invented facts ("needles")
# near the beginning, middle and end. The facts are fictional, so a model can
# only answer them from the document itself.
# ---------------------------------------------------------------------------
TOPICS = [
    "Plate tectonics describes how the rigid outer shell of the Earth is broken into large plates that move slowly over the mantle. Where plates pull apart, new crust forms at mid-ocean ridges. Where they collide, mountain ranges rise or one plate sinks beneath another in a subduction zone.",
    "Earthquakes happen when stress builds up along a fault and the rocks suddenly slip. Seismometers record the waves that spread out from the focus. The size of an earthquake is described by its magnitude, and each whole number step means roughly thirty-two times more energy.",
    "Volcanoes form where molten rock called magma reaches the surface. Shield volcanoes have gentle slopes built from runny lava, while stratovolcanoes are steep cones of alternating ash and lava layers. Volcanic gases include water vapour, carbon dioxide and sulfur dioxide.",
    "The rock cycle links igneous, sedimentary and metamorphic rocks. Weathering breaks rocks into sediment, which is buried and cemented into sedimentary rock. Heat and pressure can turn any rock into metamorphic rock, and melting produces magma that cools into igneous rock.",
    "Glaciers are large bodies of ice that move slowly downhill under their own weight. They carve U-shaped valleys, leave behind moraines of rock debris, and store a large share of the planet's fresh water. Many mountain glaciers are shrinking as average temperatures rise.",
    "The water cycle moves water between the oceans, the atmosphere and the land. Evaporation lifts water vapour into the air, condensation forms clouds, and precipitation returns water to the surface, where it flows through rivers or soaks into the ground as groundwater.",
    "The atmosphere is divided into layers. Weather happens in the troposphere, the lowest layer. Above it, the stratosphere contains the ozone layer, which absorbs much of the harmful ultraviolet radiation from the Sun.",
    "Weather fronts form where air masses of different temperatures meet. A cold front usually brings short, heavy showers and a drop in temperature, while a warm front brings longer periods of light rain. Meteorologists use pressure maps to forecast these changes.",
    "Soil forms slowly from weathered rock mixed with organic matter. A typical soil profile has a dark topsoil rich in humus, a subsoil where minerals collect, and weathered parent rock below. Healthy soil holds water and nutrients that plants need.",
    "Rivers shape the land by erosion, transport and deposition. In their upper course they cut steep V-shaped valleys, and in their lower course they form wide floodplains, meanders and oxbow lakes before reaching the sea at a delta or estuary.",
    "Deserts are regions that receive very little precipitation, and they can be hot or cold. Wind erosion forms sand dunes and rock arches, and plants such as cacti store water to survive long dry periods. Many deserts lie near thirty degrees latitude.",
    "Minerals are naturally occurring solids with a definite chemical composition and crystal structure. Geologists identify them by properties such as hardness, lustre, colour, streak and cleavage. Quartz and feldspar are the most common minerals in the crust.",
]

NEEDLES = {
    2: ("The Halvard Glacier in the Norrland Range retreated 412 metres between 1990 and 2020, "
        "according to the survey led by Dr. Ines Marlow."),
    15: ("Field station Kestrel-7 recorded a magnitude 5.8 earthquake on the Orrin Fault on "
         "14 March 2011, the strongest event in the station's history."),
    29: ("The Velmora salt flat receives an average of only 23 millimetres of rain per year, "
         "making it the driest place described in this guide."),
}

QUESTIONS = {
    "beginning": ("How far did the Halvard Glacier retreat?", 2, "412"),
    "middle": ("What magnitude earthquake did station Kestrel-7 record?", 15, "5.8"),
    "end": ("How much rain does the Velmora salt flat get each year?", 29, "23"),
}


def study_guide_pages(n_pages: int = 30, needles: dict[int, str] | None = None) -> list[str]:
    needles = NEEDLES if needles is None else needles
    pages = []
    for number in range(1, n_pages + 1):
        first = TOPICS[(number - 1) % len(TOPICS)]
        second = TOPICS[(number + 4) % len(TOPICS)]
        body = [f"Chapter {number}.", first]
        if number in needles:
            body.append(needles[number])
        body.append(second)
        pages.append("\n".join(body))
    return pages


def study_guide_pdf(n_pages: int = 30, needles: dict[int, str] | None = None) -> bytes:
    return make_pdf(
        study_guide_pages(n_pages, needles),
        title="Earth Science Study Guide",
        author="StudyGen Tests",
    )


COOKING_PAGES = [
    "Chef Ilsa Moreno's saffron risotto uses exactly 7 grams of saffron soaked in warm stock. "
    "Arborio rice is toasted in butter before the stock is added one ladle at a time.",
    "A good bread dough needs flour, water, salt and yeast. Knead it for ten minutes and let it "
    "rise until it doubles in size before shaping the loaf.",
    "To make a vinaigrette, whisk three parts olive oil with one part vinegar, then season with "
    "salt, pepper and a little mustard to help it emulsify.",
]
