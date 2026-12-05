"""Catalogue senior Science uploads while distinguishing course placement from topic review."""
import re
from pathlib import Path

CHEMISTRY_TOPICS = (
    (r'\batomic structure\b|electron configuration|isotopes?', 'Atomic Structure and Periodicity'),
    (r'titration|equilibria|equilibrium|acid and base|acids and bases|\bpH\b', 'Acids, Bases and Equilibrium'),
    (r'electrochemistry|electrolysis|galvanic|redox', 'Redox and Electrochemistry'),
    (r'polymer|organic|hydrocarbon|functional group|ester', 'Organic Chemistry and Polymers'),
    (r'stoichiometry|molar mass|moles?|limiting reactant', 'Chemical Quantities and Stoichiometry'),
    (r'covalent|ionic|metallic bond|intermolecular', 'Structure and Bonding'),
    (r'solubility|solution|precipitation', 'Solutions and Solubility'),
    (r'rates? of reaction|kinetics', 'Rates of Reaction'),
)

def senior_metadata(path, extracted):
    parts = path.parts
    text = ' '.join(extracted.split())
    subject = parts[1].title()
    unit = re.search(r'\d', parts[3]).group()
    year = '11' if int(unit) < 3 else '12'
    is_answer = bool(re.search(r'^answers?\b|\banswers?\s*(?:\(pdf\))?$', path.stem, re.I))
    practice = 'Original practice variants' in parts
    if subject == 'Physics':
        title = re.sub(r'^\d+\s*-\s*|\s*\(pdf\)$', '', path.stem, flags=re.I)
        topic = re.sub(r'^\d+\s*-\s*', '', parts[-2]) if practice else title
        if path.stem == 'Answer Key - Original Practice':
            title = f'Physics Unit {unit} – Original Practice'
            topic = parts[3].split(' - ', 1)[-1]
    else:
        lines = [' '.join(line.split()) for line in extracted.splitlines()[:12]]
        headings = [re.sub(r'^\d+(?:\.\d+)*\s+', '', line) for line in lines]
        title = next((line for line in headings if re.fullmatch(r"[A-Z][A-Za-z0-9 ’'(),:–/&-]{6,88}", line)
                      and not re.match(r'(?:name|date|class|red|details of|use the|question|copyright|www)\b', line, re.I)), '')
        topic = next((name for pattern,name in CHEMISTRY_TOPICS if re.search(pattern, title or text[:400], re.I)), '')
        if not topic:
            topic = f'Chemistry Unit {unit} Practice'
        title = f'{title or topic} – {path.stem}' if not is_answer else f'Chemistry Unit {unit} – {path.stem}'
    is_curriculum = subject == 'Physics' and (practice or path.stem == 'Answer Key - Original Practice')
    return dict(title=title, area='Science', subject=subject, pathway='ATAR', unit=f'Unit {unit}',
                year=year, years=[year], topic=topic,
                strand='Physical Sciences' if subject=='Physics' else 'Chemical Sciences',
                collection='curriculum' if is_curriculum else 'extra',
                curriculumSource='SCSA Physics ATAR syllabus (2026)' if is_curriculum else '',
                classificationNote='Placement follows the ATAR practice series and year and unit in the source collection.'
                if is_curriculum else 'Supplementary resource. Year and unit follow the uploaded folder and are provisional.',
                isAnswer=is_answer)

def attach_physics_keys(root, batch):
    import subprocess
    for name, metadata in batch.items():
        path = Path(name)
        if not metadata['included'] or path.name != 'Answer Key - Original Practice.pdf':
            continue
        try:
            key = subprocess.run(['pdftotext', str(root / path), '-'], capture_output=True,
                                 text=True, errors='replace', check=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        identifiers = set(re.findall(r'\bU[1-4]-\d{2}-\d{2}\b', key))
        for candidate, entry in batch.items():
            variant = Path(candidate)
            if (entry['included'] and variant.is_relative_to(path.parent)
                    and 'Original practice variants' in variant.parts
                    and variant.stem.split(' - ', 1)[0] in identifiers):
                entry['answerPath'] = name
