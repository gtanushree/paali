"""The demo plant: a textile processing unit in Tiruppur, with two weeks of history.

Used by the try-it sandboxes, the simulator and the tests. The people and the plant are
fictional. History is written with past timestamps, so machine memory has real records to
answer from, and a few issues are open when the demo starts at the end of the night shift.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from paali.domain.events import (
    DomainEvent,
    IssueClosed,
    IssueOpened,
    IssueResolved,
    LineRegistered,
    MachineRegistered,
    NoteRecorded,
    PersonEnrolled,
    PersonNotified,
    PlantConfigured,
)
from paali.domain.model import (
    Hazard,
    Language,
    Limit,
    LimitParameter,
    MachineState,
    NoteFields,
    Phrase,
    Role,
    Rung,
    ShiftDef,
    Unit,
    new_id,
    tag_code,
)
from paali.log.store import Store
from paali.understand.classify import classify

TZ = "Asia/Kolkata"
PLANT_NAME = "Noyyal Processing Mills"


@dataclass(frozen=True)
class DemoIds:
    plant_id: str
    machines: dict[int, str]  # number -> machine id
    people: dict[str, str]  # short name -> person id


def demo_ids(plant_id: str) -> DemoIds:
    return DemoIds(
        plant_id=plant_id,
        machines={n: f"m_{plant_id[-6:]}{n:02d}" for n in range(1, 6)},
        people={
            name: f"p_{plant_id[-6:]}{name}"
            for name in ("ramesh", "prakash", "selvi", "murugan", "karthik", "anand")
        },
    )


MACHINES: dict[int, tuple[str, dict[Language, str]]] = {
    1: (
        "A",
        {
            Language.ENGLISH: "Soft-flow dyer 1",
            Language.HINDI: "सॉफ्ट फ्लो डायर",
            Language.TAMIL: "சாஃப்ட் ஃப்ளோ டையர்",
        },
    ),
    2: (
        "A",
        {
            Language.ENGLISH: "Hydro-extractor",
            Language.HINDI: "हाइड्रो एक्सट्रैक्टर",
            Language.TAMIL: "ஹைட்ரோ எக்ஸ்ட்ராக்டர்",
        },
    ),
    3: (
        "B",
        {
            Language.ENGLISH: "Relax dryer",
            Language.HINDI: "रिलैक्स ड्रायर",
            Language.TAMIL: "ரிலாக்ஸ் டிரையர்",
        },
    ),
    4: ("B", {Language.ENGLISH: "Stenter", Language.HINDI: "स्टेंटर", Language.TAMIL: "ஸ்டென்டர்"}),
    5: ("B", {Language.ENGLISH: "Compactor", Language.HINDI: "कॉम्पैक्टर", Language.TAMIL: "காம்பாக்டர்"}),
}

PEOPLE: dict[str, tuple[str, Role, Language, tuple[str, ...], tuple[str, ...]]] = {
    # short name: (name, role, language, shifts, lines)
    "ramesh": ("Ramesh Kumar", Role.OPERATOR, Language.HINDI, ("C",), ("B",)),
    "prakash": ("Prakash Yadav", Role.OPERATOR, Language.HINDI, ("C",), ("A",)),
    "selvi": ("Selvi M.", Role.OPERATOR, Language.TAMIL, ("A",), ("B",)),
    "murugan": ("Murugan P.", Role.OPERATOR, Language.TAMIL, ("A",), ("A",)),
    "karthik": ("Karthik R.", Role.SUPERVISOR, Language.ENGLISH, ("A",), ()),
    "anand": ("Anand S.", Role.PLANT_HEAD, Language.ENGLISH, (), ()),
}


def plant_config(sandbox: bool) -> PlantConfigured:
    return PlantConfigured(
        name=PLANT_NAME,
        city="Tiruppur",
        timezone=TZ,
        shifts=(
            ShiftDef(name="A", start="06:00"),
            ShiftDef(name="B", start="14:00"),
            ShiftDef(name="C", start="22:00"),
        ),
        ack_window_minutes=15,
        handover_window_minutes=30,
        ladder=(
            Rung(role=Role.SUPERVISOR, after_minutes=15, attempts=2, retry_minutes=3),
            Rung(role=Role.PLANT_HEAD, after_minutes=25, attempts=2, retry_minutes=3),
        ),
        teach_back=True,
        sandbox=sandbox,
    )


def _local(day: date, hh: int, mm: int) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=ZoneInfo(TZ))


def _phrase(src: str, en: str) -> Phrase:
    return Phrase(src=src, en=en)


class _Writer:
    def __init__(self, store: Store, plant_id: str) -> None:
        self.store, self.plant_id = store, plant_id

    async def put(self, event: DomainEvent, actor: str, at: datetime) -> None:
        await self.store.append(self.plant_id, event, actor, at)

    async def issue(
        self,
        machine_id: str,
        person_id: str,
        language: Language,
        at: datetime,
        fields: NoteFields,
        transcript: str,
    ) -> tuple[str, str]:
        issue_id, note_id = new_id("is"), new_id("n")
        note_class, reasons = classify(fields, transcript)
        await self.put(
            IssueOpened(issue_id=issue_id, machine_id=machine_id, note_id=note_id),
            f"person:{person_id}",
            at,
        )
        await self.put(
            NoteRecorded(
                note_id=note_id,
                issue_id=issue_id,
                machine_id=machine_id,
                person_id=person_id,
                session_id=new_id("s"),
                language=language,
                fields=fields,
                note_class=note_class,
                class_reasons=reasons,
                readback="",
                corrections=0,
                confirmed=True,
                transcript=(transcript,),
            ),
            f"person:{person_id}",
            at,
        )
        return issue_id, note_id


async def seed_plant(store: Store, plant_id: str, start: datetime, sandbox: bool) -> DemoIds:
    """Write the demo plant. `start` is the plant time the demo begins at (05:40 local)."""
    ids = demo_ids(plant_id)
    w = _Writer(store, plant_id)
    day = start.astimezone(ZoneInfo(TZ)).date()
    setup = _local(day - timedelta(days=21), 9, 0)
    await w.put(plant_config(sandbox), "admin:setup", setup)
    for line_id, name in (("A", "Line A · Dyeing"), ("B", "Line B · Finishing")):
        await w.put(LineRegistered(line_id=line_id, name=name), "admin:setup", setup)
    for number, (line, names) in MACHINES.items():
        await w.put(
            MachineRegistered(
                machine_id=ids.machines[number],
                line_id=line,
                number=number,
                name=names,
                tag=tag_code(),
            ),
            "admin:setup",
            setup,
        )
    for short, (name, role, language, shifts, lines) in PEOPLE.items():
        person_id = ids.people[short]
        await w.put(
            PersonEnrolled(
                person_id=person_id,
                name=name,
                role=role,
                language=language,
                shifts=shifts,
                lines=lines,
            ),
            "admin:setup",
            setup,
        )
        await w.put(
            PersonNotified(
                person_id=person_id, notice_version="2026-11", language=language, channel="voice"
            ),
            "admin:setup",
            setup,
        )

    p, m = ids.people, ids.machines

    # --- history: closed issues, for machine memory ---------------------------------
    d1 = day - timedelta(days=18)
    issue, _ = await w.issue(
        m[4],
        p["ramesh"],
        Language.HINDI,
        _local(d1, 3, 20),
        NoteFields(
            problem=_phrase(
                "बेयरिंग से आवाज़ आ रही है, गरम भी है", "bearing making noise and running hot"
            ),
            action=_phrase("ग्रीस डाली", "applied grease"),
            state=MachineState.RUNNING_RESTRICTED,
            pending=_phrase("बेयरिंग चेक करना है", "bearing to be checked"),
            limit=Limit(parameter=LimitParameter.SPEED, value=70, unit=Unit.PERCENT),
            hazards=(Hazard.OVERHEATING, Hazard.ABNORMAL_NOISE),
        ),
        "बेयरिंग से आवाज़ आ रही है, गरम भी है, ग्रीस डाली, सत्तर परसेंट से ऊपर मत चलाना",
    )
    await w.put(
        IssueResolved(
            issue_id=issue,
            machine_id=m[4],
            person_id=p["murugan"],
            how=_phrase("பேரிங் மாற்றப்பட்டது", "bearing replaced"),
            needs_signoff=True,
        ),
        f"person:{p['murugan']}",
        _local(d1 + timedelta(days=1), 11, 5),
    )
    await w.put(
        IssueClosed(
            issue_id=issue,
            machine_id=m[4],
            by=p["karthik"],
            note="Bearing replaced, checked running at full speed.",
        ),
        f"person:{p['karthik']}",
        _local(d1 + timedelta(days=1), 12, 0),
    )

    d2 = day - timedelta(days=9)
    issue, _ = await w.issue(
        m[1],
        p["murugan"],
        Language.TAMIL,
        _local(d2, 10, 40),
        NoteFields(
            problem=_phrase("கதவு கேஸ்கெட்டில் நீராவி கசிவு", "steam leaking from the door gasket"),
            action=_phrase("கேஸ்கெட்டை இறுக்கினோம்", "tightened the gasket"),
            state=MachineState.RUNNING,
            pending=_phrase("கேஸ்கெட் மாற்ற வேண்டும்", "gasket to be replaced"),
            hazards=(Hazard.LEAK,),
        ),
        "கதவு கேஸ்கெட்டில் நீராவி கசிவு, இறுக்கினோம், மாற்ற வேண்டும்",
    )
    await w.put(
        IssueResolved(
            issue_id=issue,
            machine_id=m[1],
            person_id=p["prakash"],
            how=_phrase("गैस्केट बदल दिया", "gasket replaced"),
            needs_signoff=True,
        ),
        f"person:{p['prakash']}",
        _local(d2 + timedelta(days=1), 2, 15),
    )
    await w.put(
        IssueClosed(issue_id=issue, machine_id=m[1], by=p["karthik"], note="New gasket fitted."),
        f"person:{p['karthik']}",
        _local(d2 + timedelta(days=1), 7, 30),
    )

    d3 = day - timedelta(days=4)
    issue, _ = await w.issue(
        m[3],
        p["selvi"],
        Language.TAMIL,
        _local(d3, 12, 10),
        NoteFields(
            problem=_phrase("லிண்ட் ஃபில்டர் அடைப்பு", "lint filter clogged"),
            action=_phrase("பாதி சுத்தம் செய்தோம்", "cleaned it partly"),
            state=MachineState.RUNNING,
            pending=_phrase("முழு சுத்தம்", "full clean"),
        ),
        "லிண்ட் ஃபில்டர் அடைப்பு, பாதி சுத்தம் செய்தோம், முழு சுத்தம் பாக்கி",
    )
    await w.put(
        IssueResolved(
            issue_id=issue,
            machine_id=m[3],
            person_id=p["ramesh"],
            how=_phrase("फिल्टर पूरा साफ़ किया", "filter fully cleaned"),
            needs_signoff=False,
        ),
        f"person:{p['ramesh']}",
        _local(d3 + timedelta(days=1), 1, 0),
    )

    # --- tonight: issues open when the demo starts -----------------------------------
    tonight = start.astimezone(ZoneInfo(TZ))
    await w.issue(
        m[1],
        p["prakash"],
        Language.HINDI,
        tonight - timedelta(hours=4, minutes=10),
        NoteFields(
            problem=_phrase(
                "दरवाज़े की गैस्केट से भाप लीक हो रही है", "steam leaking from the door gasket"
            ),
            action=_phrase("कुछ नहीं, बस नज़र रखी", "nothing, kept watch"),
            state=MachineState.RUNNING_RESTRICTED,
            pending=_phrase("गैस्केट बदलनी है", "gasket to be replaced"),
            limit=Limit(parameter=LimitParameter.PRESSURE, value=2, unit=Unit.BAR),
            hazards=(Hazard.LEAK,),
        ),
        "दरवाज़े की गैस्केट से भाप लीक हो रही है, प्रेशर दो बार से ऊपर मत ले जाना, गैस्केट बदलनी है",
    )
    await w.issue(
        m[3],
        p["ramesh"],
        Language.HINDI,
        tonight - timedelta(hours=2, minutes=30),
        NoteFields(
            problem=_phrase("लिंट फिल्टर फिर से भर गया है", "lint filter clogged again"),
            action=_phrase("थोड़ा साफ़ किया", "cleaned a little"),
            state=MachineState.RUNNING,
            pending=_phrase("पूरा साफ़ करना है", "full clean needed"),
        ),
        "लिंट फिल्टर फिर से भर गया है, थोड़ा साफ़ किया, पूरा साफ़ करना है",
    )
    return ids


def demo_start(today: date) -> datetime:
    """05:40 local on the given day: the night shift is ending."""
    return _local(today, 5, 40)
