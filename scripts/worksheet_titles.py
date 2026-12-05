"""Generate readable catalogue and download names from reviewed worksheet metadata."""
import re
from collections import defaultdict
from pathlib import Path

HASH_SUFFIX = re.compile(r'[\s._-]+(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,9}$', re.I)
GENERIC = re.compile(r'(?:(?:student |activity )?worksheet|worksheet \d+|student activity|activity sheet|untitled|extra worksheets?|(?:end of )?chapter (?:review questions|puzzles|summary)|practice exam|review questions|answer key|answers)$', re.I)
CODE = re.compile(r'(?:[a-z]{0,14}\d[a-z0-9]*|[0-9]+)(?:\s+\d{1,4})?$', re.I)
CODED_WORDS = re.compile(r'(?:\d{2}\s+(?:fillable|non fillable|denom|proper|mixed|subtraction|addition)\b|(?:like|similar|equal|unlike) denom$)', re.I)
BAD_HEADING = re.compile(r'^(?:name\b|date\b|directions?\b|instructions?\b|copyright\b|score\b|page\s+\d|\d+\s|https?:|©)', re.I)

def clean_title(text):
    title = re.sub(r'\.(?:pdf|docx?|odt|rtf|txt)$', '', str(text).strip(), flags=re.I)
    title = ' '.join(title.replace('_', ' ').split())
    title = HASH_SUFFIX.sub('', title).strip()
    title = re.sub(r'\s*\(pdf\)$', '', title, flags=re.I).strip()
    return re.sub(r'^P\d{1,3}(?:\s+\d{1,3})?\s+(?=[A-Za-z])', '', title, flags=re.I)

def heading_from_text(text):
    for line in text.lstrip().splitlines()[:5]:
        heading = ' '.join(line.strip().split())
        if not heading or BAD_HEADING.search(heading):
            continue
        heading = re.split(r'\s+(?:Name|Date|Score)\s*:|_{3,}', heading, maxsplit=1, flags=re.I)[0].strip()
        if (8 <= len(heading) <= 95 and len(re.findall(r'[a-zA-Z]{2,}', heading)) >= 2
                and not GENERIC.fullmatch(heading) and not re.match(r'^(?:find|solve|calculate|complete|match|write|use)\s+each\b', heading, re.I)):
            return clean_title(heading)
        break
    return ''

def maths_fractions_title(title):
    if not CODED_WORDS.search(title) or 'fraction' not in title.lower():
        return ''
    label = title.lower()
    operations = (('addition subtraction', 'Adding and Subtracting'), ('subtraction', 'Subtracting'),
                  ('addition', 'Adding'), ('multiplication', 'Multiplying'), ('division', 'Dividing'))
    operation = next((display for keyword, display in operations if keyword in label), 'Working with')
    details = []
    if 'mixed' in label:
        details.append('Mixed Numbers')
    elif 'proper' in label:
        details.append('Proper Fractions')
    if re.search(r'\b(?:unlike|different|dissimilar) denom', label):
        details.append('Unlike Denominators')
    elif re.search(r'\b(?:like|equal|same) denom', label):
        details.append('Like Denominators')
    elif 'similar denom' in label:
        details.append('Related Denominators')
    if 'non fillable' not in label and 'fillable' in label:
        details.append('Fillable')
    return operation + ' Fractions' + (' – ' + ', '.join(details) if details else '')

def descriptive_title(item):
    title = clean_title(item.get('title', ''))
    topic = clean_title(item.get('supportingTopic') or item.get('topic') or '')
    subject = item.get('subject') or item.get('area') or 'Classroom'
    if GENERIC.fullmatch(title):
        chapter = re.search(r'/Scipad/[^/]+?\s+[-–]\s+([^/]+)/', item.get('id', ''), re.I)
        if chapter:
            return f'{clean_title(chapter.group(1))} – {title}'
        if title.casefold() == 'practice exam':
            return f'{subject} Practice Exam'
    weak = not title or CODE.fullmatch(title) or GENERIC.fullmatch(title)
    if weak and title and not CODE.fullmatch(title) and topic and 'practice' not in topic.lower() and not GENERIC.fullmatch(topic):
        return f'{topic} – {title}'
    if weak or CODED_WORDS.search(title):
        return (maths_fractions_title(title) or heading_from_text(item.get('searchText', '')) or
                (f'{topic} – Worksheet' if topic and not GENERIC.fullmatch(topic) and topic != subject else f'{subject} Practice Worksheet'))
    return title[:1].upper() + title[1:]

def download_name(title, original):
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', title)
    return ' '.join(safe.split()).strip(' .') + Path(original).suffix.lower()

def apply_catalogue_titles(rows):
    duplicates = defaultdict(list)
    for row in rows:
        row['title'] = descriptive_title(row)
        if row.get('resourceType') == 'Answer Key' and not re.search(r'answer key$', row['title'], re.I):
            row['title'] += ' – Answer Key'
        duplicates[(row['subject'], row['year'], row['title'].casefold())].append(row)
    for group in duplicates.values():
        if len(group) > 1:
            for number, row in enumerate(sorted(group, key=lambda row: row['id'].casefold()), 1):
                row['title'] += f' – Set {number}'
        for row in group:
            row['worksheet']['name'] = download_name(row['title'], row['worksheet']['name'])
            if row.get('answer'):
                row['answer']['name'] = download_name(row['title'] + ' – Answer Key', row['answer']['name'])
