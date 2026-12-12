"""Review the explicitly listed December worksheet PDFs during the catalogue build."""
from senior_uploads import attach_physics_keys, attach_senior_keys, senior_metadata
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

AREAS = {
    'english': 'English', 'health-and-physical-education': 'Health and Physical Education',
    'humanities-and-social-sciences': 'Humanities and Social Sciences', 'languages': 'Languages',
    'mathematics': 'Mathematics', 'science': 'Science', 'technologies': 'Technologies',
    'the-arts': 'The Arts',
}
MATH_SOURCE = 'SCSA Mathematics Years 7–10 Scope and Sequence (2026)'
SCIENCE_SOURCE = 'SCSA Science Years 7–10 Scope and Sequence (2026)'
NUMBER = 'Number and Algebra'
GEOMETRY = 'Measurement and Geometry'
STATISTICS = 'Probability and Statistics'
CHEMISTRY = 'Chemical Sciences'
EARTH = 'Earth and Space Sciences'
MATH_RULES = (
    (r'systems of equations|simultaneous equations', '10', NUMBER, 'Simultaneous Linear Equations'),
    (r'quadratic equations|quadratics factoring|quadratic formula', '10', NUMBER, 'Solving Quadratic Equations'),
    (r'pythagor', '8', GEOMETRY, 'Pythagoras’ Theorem'),
    (r'stem and leaf|stem and-leaf|outliers', '8', STATISTICS, 'Data Displays and Outliers'),
    (r'mean median|mean mode|mean, median|mean, mode', '7', STATISTICS, 'Mean, Median, Mode and Range'),
    (r'geometry (?:identify|naming|comsup) angles?|complementary.*supplementary|angles.*parallel lines', '7', GEOMETRY, 'Shapes, Angles and Geometric Constructions'),
    (r'integers (?:0[346]|multiplication|division|all)|negative fractions', '8', NUMBER, 'Operations with Rational Numbers'),
    (r'integers (?:0[125]|addition|subtraction|compare|order)', '7', NUMBER, 'Integers and the Number Line'),
    (r'linear equations.*(?:combining terms|both sides)|variables on both sides', '8', NUMBER, 'Linear Equations'),
    (r'linear equations.*(?:one step|two step)', '7', NUMBER, 'Linear Equations'),
    (r'order (?:\d+ ?)?fractions|compare fractions', '7', NUMBER, 'Comparing Fractions and Rational Numbers'),
)
SCIENCE_RULES = (
    (r'igneous rocks|sedimentary rocks', '8', EARTH, 'Rocks and the Rock Cycle'),
    (r'convergent and divergent boundaries', '8', EARTH, 'Plate Tectonics'),
    (r'parallel and series circuits|series and parallel circuits', '8', 'Physical Sciences', 'Electrical Circuits'),
    (r'metamorphic rocks|rock testing sorting', '8', EARTH, 'Rocks and the Rock Cycle'),
    (r'energy stores transfers', '8', 'Physical Sciences', 'Energy Transfers and Transformations'),
    (r'forces motion', '7', 'Physical Sciences', 'Forces and Motion'),
    (r'waves sound', '9', 'Physical Sciences', 'Sound Waves'),
    (r'eclipses?', '7', EARTH, 'Earth, Sun and Moon'),
    (r'rate of (?:a )?reaction|reaction rates?', '10', CHEMISTRY, 'Rates of Reaction'),
    (r'balancing chemical equations', '9', CHEMISTRY, 'Chemical Equations'),
    (r'periodic trends|mendeleev', '9', CHEMISTRY, 'Periodic Table'),
    (r'covalent bonding|covalent structure|structure and bonding|spot the bonding', '10', CHEMISTRY, 'Chemical Bonding'),
    (r'acids and bases student', '10', CHEMISTRY, 'Patterns of Chemical Reactions'),
    (r'representing elements and compounds|understanding of atoms molecules and elements', '8', CHEMISTRY, 'Elements and Compounds'),
)
EXTRA_RULES = {
    'Mathematics': (
        (r'fraction|decimal|percent|integer|multipli|divis|money|coin|addition|subtraction|rounding|number|place value|arithmetic', NUMBER, 'Number Skills'),
        (r'algebra|equation|expression|polynomial|quadratic|factoring', NUMBER, 'Algebra Practice'),
        (r'geometry|angle|circle|metric|perimeter|area|volume|shape|measurement', GEOMETRY, 'Measurement and Geometry Practice'),
        (r'probability|spinner|plots?|data', STATISTICS, 'Probability and Statistics Practice'),
    ),
    'English': (
        (r'characteri[sz]ation|theme|poetry|poem|figurative|simile|metaphor', 'Literature', 'Literary Analysis'),
        (r'grammar|punctuation|sentence|noun|adjective|verb|spelling|vocabulary', 'Language', 'Grammar and Vocabulary'),
        (r'writing|persua|essay', 'Literacy', 'Writing'),
        (r'comprehension|inferences?|main idea|reading|context clues', 'Literacy', 'Reading Comprehension'),
    ),
    'Science': (
        (r'atom|metallic|bond|titration|organic|acid|ph |mole|equilibrium|electrolysis|polymer', CHEMISTRY, 'Chemistry Practice'),
        (r'planet|astronomy|atmospher|space|cryosphere|ozone|heat dome|energy budget', EARTH, 'Earth and Space Science Practice'),
    ),
}
LANGUAGES = ('French', 'German', 'Indonesian', 'Italian', 'Japanese', 'Mandarin', 'Spanish', 'Chinese', 'Korean')
MATCH_TASK = re.compile(r'\b(?:students? (?:will|should|must|can)|find each|find the|fill in|simplify|graph each|order each|round each|subtract each|add each|multiply each|divide each|colou?r the|unjumble|tick all|tick the|calculate|explain|solve|identify|describe|compare|complete|write|draw|circle|worksheet|exercises?|questions?|activities|match|answer key|true or false)\b|[=?]', re.I)
NON_WORKSHEET = re.compile(r'worksheet pack|deed of consent|teacher.s notes|teacher handbook|interpretive guide|lesson plan|online learning resource|answer sheet template', re.I)
ANSWER_SUFFIX = re.compile(r'\s*(?:teacher answers?|answer keys?|answer sheets?|solutions|answers)\s*$', re.I)

def clean_title(path):
    title = re.sub(r'\s+[0-9a-f]{7,9}$', '', path.stem, flags=re.I)
    return re.sub(r'\s+', ' ', re.sub(r'[_-]+', ' ', title)).strip()

def placement(area, title, text):
    label = title.lower()
    if area == 'Mathematics':
        rules, source = MATH_RULES, MATH_SOURCE
    elif area == 'Science':
        rules, source = SCIENCE_RULES, SCIENCE_SOURCE
        if re.search(r'atomic structure|atom model|atom structure|structure of the atom|atoms and ions', label):
            if re.search(r'atomic number|mass number|isotope|electron shells?', text, re.I):
                return area, '9', CHEMISTRY, 'Atomic Structure', SCIENCE_SOURCE
            if re.search(r'protons?|neutrons?|electrons?', text, re.I):
                return area, '8', CHEMISTRY, 'Atoms, Elements and Compounds', SCIENCE_SOURCE
    else:
        rules, source = (), ''
    for pattern, year, strand, topic in rules:
        if re.search(pattern, label):
            return area, year, strand, topic, source
    for pattern, strand, topic in EXTRA_RULES.get(area, ()):
        if re.search(pattern, label):
            return area, '', strand, topic, ''
    subject = area
    if area == 'Languages':
        subject = next((language for language in LANGUAGES if re.search(r'\b' + language + r'\b', title, re.I)), area)
    elif area == 'Humanities and Social Sciences':
        for pattern, name in ((r'econom|inflation|market|budget', 'Economics and Business'),
                              (r'ballot|electorat|election|human rights|democra', 'Civics and Citizenship'),
                              (r'museum|histor|heritage', 'History')):
            if re.search(pattern, label):
                subject = name
                break
    elif area == 'The Arts' and re.search(r'art|paint|drawing|renaissance|photograph', label):
        subject = 'Visual Arts'
    return subject, '', 'Extra Worksheets', subject + ' Practice', ''

def extract_text(path):
    command = ['pdftotext', '-f', '1', '-l', '4', '-layout']
    if path.suffix.lower() == '.pdf':
        pdf = path
        return subprocess.run([*command, str(pdf), '-'], capture_output=True, check=True,
                              timeout=30).stdout.decode('utf-8', errors='replace')
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        subprocess.run(['soffice', '-env:UserInstallation=' + (temp/'profile').as_uri(),
                        '--headless', '--convert-to', 'pdf', '--outdir', directory, str(path)],
                       capture_output=True, check=True, timeout=75)
        return subprocess.run([*command, str(temp/(path.stem+'.pdf')), '-'], capture_output=True,
                              check=True, timeout=30).stdout.decode('utf-8', errors='replace')

def pending_collection(path, extracted, title):
    parts = path.parts
    area = parts[1].lower()
    if area == 'mathematics' and parts[2].lower() in {'applications','specialist','methods'}:
        subject = 'Mathematics ' + parts[2].title()
        unit = re.fullmatch(r'U([1-4])',parts[3],re.I)
        year = ('11' if int(unit[1]) < 3 else '12') if unit else ''
        lines = [' '.join(line.split()) for line in extracted.splitlines()[:20]]
        candidates = [line for line in lines if 10 <= len(line) <= 110 and
                      re.match(r'[A-Za-z]',line) and not re.search(
                          r'\bworksheet\b|math\s*notion|^numberbender$|more free|college mathematics|learning objectives|^(?:name|date|score|choose|show|instructions)',line,re.I)]
        topic = (candidates[0] if candidates else 'Course Practice').rstrip('.')
        match = re.search(r'\bgrade\s*(\d{1,2})', extracted[:400], re.I)
        if match and int(match[1]) <= 10:
            year = ''
        strand = next((name for pattern,name,_ in EXTRA_RULES['Mathematics']
                       if re.search(pattern,topic,re.I)), 'Extra Worksheets')
        return dict(area='Mathematics',subject=subject,title=f'{topic} – {path.stem}',
                    pathway='ATAR',unit=f'Unit {unit[1]}' if unit and year else '',
                    year=year,years=[year] if year else [],strand=strand,topic=topic,
                    classificationNote='Supplementary practice. Course and any year or unit labels follow the upload folder and are provisional.')
    if area == 'economics':
        return dict(area='Humanities and Social Sciences',subject='Economics',title=title,
                    strand='Economics',topic=title)
    if area == 'physics' and 'Reference' in parts:
        return dict(area='Science',subject='Physics',title=f'{parts[2]} – {title}',
                    strand='Physical Sciences',topic='Reference Sheets')
    if area == 'psychology' and not re.fullmatch(r'U[1-4]',parts[2],re.I):
        return dict(area='Science',subject='Psychology',title=title,
                    strand='Psychology',topic='Psychological Theorists' if 'theorist' in title.lower() else title)
    return None

def inspect(root, relative):
    path = root / relative
    title = clean_title(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:20]
    if NON_WORKSHEET.search(title):
        return relative, dict(hash=digest, included=False, qualityNote='Teacher material, template or multi-resource pack held for separate review.')
    try:
        extracted = extract_text(path)
    except (OSError, subprocess.SubprocessError):
        return relative, dict(hash=digest, included=False, qualityNote='Document text could not be extracted. Visual review required.')
    text = re.sub(r'\s+', ' ', extracted).strip()
    collection = pending_collection(Path(relative), extracted, title)
    if collection is not None:
        if len(text) < 75:
            return relative, dict(hash=digest, included=False, qualityNote='Visual review required for this document.')
        result_type = 'Reference Sheet' if collection['topic']=='Reference Sheets' else 'Worksheet'
        result = dict(year='',years=[],collection='extra',isAnswer=False,resourceType=result_type,
                      resourceTypes=[result_type],hash=digest,included=True,searchText=text[:500],
                      reviewStatus='Screened',useOriginalPreview=path.suffix.lower()=='.pdf',downloadName=path.name)
        return relative, {**result, **collection}
    if Path(relative).parts[1].lower() in {'physics', 'chemistry', 'psychology', 'human-biology'}:
        if len(text) < 75:
            return relative, dict(hash=digest, included=False, qualityNote='Visual review required for this PDF.')
        if re.search(r'\bcourse description\b', text[:2500], re.I) and re.search(r'\b(?:office hours|instructor|course syllabus)\b', text[:1500], re.I):
            return relative, dict(hash=digest, included=False, qualityNote='Course outline.')
        result = senior_metadata(Path(relative), extracted)
        result_type = 'Answer Key' if result['isAnswer'] else ('Worksheet' if MATCH_TASK.search(text) else 'Information Sheet')
        return relative, dict(result, hash=digest, included=True, searchText=text[:1500],
                              resourceType=result_type, resourceTypes=[result_type],
                              reviewStatus='Screened', useOriginalPreview=True, downloadName=path.name)
    if len(text) < 75 or not MATCH_TASK.search(text):
        return relative, dict(hash=digest, included=False, qualityNote='Worksheet task could not be confirmed from the first four pages. Visual review required.')
    area = AREAS[Path(relative).parts[1]]
    label = title
    if area == 'Mathematics' and not re.search(r'[a-z]{5}', title, re.I):
        headings = (line.strip() for line in extracted.splitlines())
        heading = next((line for line in headings if re.fullmatch(
            r"[A-Za-z][A-Za-z0-9 ,’'().–-]{7,65}", line) and not line.lower().startswith(('name', 'date'))), '')
        if heading:
            label = heading + ' – ' + title
    title = label
    subject, year, strand, topic, source = placement(area, title, text)
    if year == '10' and topic in {'Solving Quadratic Equations', 'Simultaneous Linear Equations'}:
        note = 'Topic practice supporting Year 10 content, including optional algebraic methods where applicable.'
    elif year:
        note = 'Topic-level placement based on worksheet content and the SCSA scope and sequence.'
    else:
        note = 'Supplementary practice. A specific SCSA year has not been assigned.'
    answer = bool(ANSWER_SUFFIX.search(title))
    title = ANSWER_SUFFIX.sub('', title).strip() if answer else title
    contains_answers = not answer and re.search(r'answer (?:key|page)|math-drills.com.*?answers', text, re.I)
    if contains_answers:
        note += ' The original PDF includes an answer section.'
    return relative, dict(hash=digest, included=True, title=title,
                          area=area, subject=subject, strand=strand, topic=topic, year=year,
                          years=[year] if year else [], collection='curriculum' if year else 'extra',
                          classificationNote=note, curriculumSource=source,
                          searchText=text[:600], resourceType='Answer Key' if answer else 'Worksheet',
                          resourceTypes=['Answer Key'] if answer else ['Worksheet'], isAnswer=answer,
                          reviewStatus='Screened', useOriginalPreview=path.suffix.lower()=='.pdf',
                          downloadName=path.name)

def review(root, existing):
    for manifest in sorted((root / 'catalogue' / 'reviewed-uploads').glob('*-paths.txt')):
        batch_name = manifest.stem.removesuffix('-paths')
        batch_path = root / 'catalogue' / 'metadata-batches' / f'zz-{batch_name}-reviewed.json'
        review_batch(root, existing, manifest, batch_path)

def review_batch(root, existing, manifest, batch_path):
    if batch_path.exists():
        return
    paths = [path for path in manifest.read_text().splitlines()
             if (root / path).is_file() and (path not in existing or existing[path].get('hash') != hashlib.sha256((root/path).read_bytes()).hexdigest()[:20])]
    hashes = {metadata['hash'] for metadata in existing.values()
              if metadata.get('included') and metadata.get('hash')}
    batch = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for path, metadata in pool.map(lambda path: inspect(root, path), paths):
            digest = metadata['hash']
            if metadata['included'] and digest in hashes:
                metadata.update(included=False, qualityNote='Byte-identical duplicate of another included resource.')
            if metadata['included']:
                hashes.add(digest)
            batch[path] = metadata
    groups = {}
    for path, metadata in batch.items():
        if not metadata['included']:
            continue
        key = (metadata['area'], re.sub(r'\s+worksheet$', '', metadata['title'], flags=re.I).casefold())
        groups.setdefault(key, []).append((path, metadata))
    for entries in groups.values():
        keys = [path for path, metadata in entries if metadata['isAnswer']]
        students = [path for path, metadata in entries if not metadata['isAnswer']]
        if len(keys) == len(students) == 1:
            for _, metadata in entries:
                metadata.update(pairId=students[0], answerPath=keys[0])
    attach_physics_keys(root, batch)
    attach_senior_keys(root, batch)
    batch_path.write_text(json.dumps(batch, ensure_ascii=False, separators=(',', ':')) + '\n')
    existing.update(batch)
    print(f'Worksheet upload review ({manifest.stem}): {len(batch)} checked, {sum(row["included"] for row in batch.values())} included.')
