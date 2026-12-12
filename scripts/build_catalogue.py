#!/usr/bin/env python3
"""Index committed worksheets, retaining reviewed placements, answer links, previews and readable titles."""
import collections,concurrent.futures,hashlib,json,re,subprocess,tempfile
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import quote
ROOT=Path(__file__).resolve().parents[1]
UPLOADS=ROOT/'uploads'; OUTPUT=ROOT/'catalogue/worksheets.json'
EXTENSIONS={'.pdf','.doc','.docx','.txt','.rtf','.odt','.png','.jpg','.jpeg'}
META_FILE=ROOT/'catalogue/resource-metadata.json'
META=json.loads(META_FILE.read_text()) if META_FILE.exists() else {}
# Reviewed batches are additive so interrupted uploads retain their checkpoint.
for batch_metadata in sorted((ROOT/'catalogue/metadata-batches').glob('*.json')):
 META.update(json.loads(batch_metadata.read_text()))
# Hand-reviewed year placements take precedence over older upload batches.
YEAR_OVERRIDES=ROOT/'catalogue/year-placement-overrides.json'
if YEAR_OVERRIDES.exists():
 for path,placement in json.loads(YEAR_OVERRIDES.read_text()).items():
  if path in META and META[path].get('hash')==placement.get('hash'):
   META[path].update({k:placement[k] for k in ('year','years','classificationNote','collection','topic','supportingTopic','strand','keywords') if k in placement})
# Descriptive display titles and downloaded filenames survive catalogue rebuilds.
NAMES_FILE=ROOT/'catalogue/resource-names.json'
if NAMES_FILE.exists():
 for path,naming in json.loads(NAMES_FILE.read_text()).items():
  if path in META and META[path].get('hash')==naming.get('hash'):
   META[path].update({k:naming[k] for k in ('title','downloadName')})
from review_december_uploads import review
from worksheet_titles import apply_catalogue_titles

STOP=set('the and for are with this that from your you name date class worksheet what which how when where these they have will into using their each write answer answers students student page year science biological sciences question questions following below above activity sheet not can all has was were its use one two three www com https http org pdf doc school label labels john wiley sons australia workbook chapter copyright'.split())
def url(p):return '/'.join(quote(s,safe='') for s in p.relative_to(ROOT).parts)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()[:20]
def document_assets(p,h):
 assets=ROOT/'catalogue/previews';assets.mkdir(parents=True,exist_ok=True)
 pdf=p if p.suffix.lower()=='.pdf' else assets/(h+'.pdf');image=assets/(h+'.png')
 if p.suffix.lower() in {'.png','.jpg','.jpeg'}:
  if not pdf.exists():
   from PIL import Image
   Image.open(p).convert('RGB').save(pdf,'PDF',resolution=100)
 elif p.suffix.lower()!='.pdf' and not pdf.exists():
  with tempfile.TemporaryDirectory() as td:
   subprocess.run(['soffice','-env:UserInstallation=file://'+td+'/profile','--headless','--convert-to','pdf','--outdir',td,str(p)],check=True,capture_output=True,timeout=120)
   converted=Path(td)/(p.stem+'.pdf')
   if not converted.exists():raise RuntimeError('No PDF produced')
   pdf.write_bytes(converted.read_bytes())
 if not image.exists():subprocess.run(['pdftoppm','-f','1','-singlefile','-scale-to','700','-png',str(pdf),str(image.with_suffix(''))],check=True,capture_output=True,timeout=90)
 return dict(thumbnail=url(image),previewUrl=url(pdf))
def original_pdf_thumbnail(pdf, content_hash):
 """Cache a small first-page image while retaining the original PDF for the viewer."""
 assets=ROOT/'catalogue/previews'
 assets.mkdir(parents=True,exist_ok=True)
 image=assets/(content_hash+'.jpg')
 if not image.is_file():
  with tempfile.TemporaryDirectory(dir=assets) as temporary:
   prefix=Path(temporary)/'page'
   subprocess.run([
    'pdftoppm','-f','1','-l','1','-singlefile','-scale-to','320',
    '-jpeg','-jpegopt','quality=78,optimize=y',str(pdf),str(prefix),
   ],check=True,capture_output=True,timeout=45)
   prefix.with_suffix('.jpg').replace(image)
 return url(image)

def resource_added_date(path,h,dates,now):
 # A stable path retains its date after edits; the content hash carries it through renames.
 by_path=dates.setdefault('byPath',{});by_hash=dates.setdefault('byHash',{})
 added=by_path.get(path) or by_hash.get(h) or now
 by_path.setdefault(path,added);by_hash.setdefault(h,added)
 return added

def write_pages_config(rows, withheld):
 """Keep unpublished uploads and unused cached previews out of the Pages artifact."""
 from urllib.parse import unquote
 linked = set()
 for row in rows:
  linked.update(unquote(row[field]) for field in ('thumbnail', 'previewUrl') if row.get(field))
  linked.update(unquote(row[field]['url']) for field in ('worksheet', 'answer') if row.get(field))
 inactive = {entry['path'] for entry in withheld}
 tracked = subprocess.check_output(
  ['git', 'ls-files', '-z', '--', 'uploads', 'catalogue/previews'],
  cwd=ROOT, text=True,
 ).split('\0')
 paths = {path for path in tracked if path}
 # Protect a folder if it contains any file which is published or used outside the index.
 def can_exclude(path):
  return path not in linked and (path in inactive or path.startswith('catalogue/previews/'))
 keep_dirs = {parent.as_posix() for path in paths | linked if not can_exclude(path)
              for parent in Path(path).parents}
 exclusions = {'uploads', 'catalogue/previews/*.pdf'}
 for path in paths:
  if not can_exclude(path):
   continue
  item = next((p.as_posix() for p in reversed(Path(path).parents)
               if p.as_posix() not in keep_dirs and p.as_posix() not in ('.', 'uploads', 'catalogue')), path)
  exclusions.add(item)
 config = '# Generated by scripts/build_catalogue.py. Source files stay in Git.\n'
 config += 'exclude:\n' + ''.join(
  '  - ' + json.dumps(path, ensure_ascii=False) + '\n' for path in sorted(exclusions)
 )
 (ROOT/'_config.yml').write_text(config)

def main():
 review(ROOT, META)
 dates_file=ROOT/'catalogue/resource-added-dates.json'
 added_dates=json.loads(dates_file.read_text()) if dates_file.exists() else {}
 indexed_at=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
 entries=[];failures=[];thumbnail_failures=[];withheld=[]
 for p in sorted(UPLOADS.rglob('*'),key=lambda p:str(p).lower()):
  if not p.is_file()or p.suffix.lower()not in EXTENSIONS:continue
  path=p.relative_to(ROOT).as_posix();h=digest(p);m=META.get(path,{})
  valid=m.get('hash')==h
  if valid and m.get('included') is False:
   withheld.append(dict(path=path,reason=m.get('qualityNote','Excluded after review')))
   continue
  if not valid:
   withheld.append(dict(path=path,reason='New or changed upload awaiting content, usefulness and curriculum review.'))
   continue
  entries.append(dict(path=path,p=p,h=h,meta=m))
 groups=collections.defaultdict(list)
 for e in entries:groups[e['meta'].get('pairId',e['path'])].append(e)
 entries_by_path={e['path']:e for e in entries}
 rows=[];matched=set()
 for e in entries:
  m=e['meta'];group=groups[m.get('pairId',e['path'])]
  students=[a for a in group if not a['meta'].get('isAnswer')]
  if m.get('isAnswer') and students:continue
  keys=[a for a in group if a['meta'].get('isAnswer')]
  answer=None
  if not m.get('isAnswer') and m.get('answerPath'):
   preferred=entries_by_path.get(m['answerPath'])
   if preferred and preferred['meta'].get('isAnswer'):
    answer=preferred
   elif keys:
    answer=sorted(keys,key=lambda k:(k['p'].suffix.lower()!='.pdf',k['path']))[0]
   if answer:matched.add(answer['path'])
  text=m.get('searchText','')
  words=[w for w,c in collections.Counter(re.findall(r'[a-z]{4,}',text.lower())).most_common(120)if w not in STOP][:14]
  kws=list(dict.fromkeys(m.get('keywords',[])+words))[:32]
  rows.append(dict(addedAt=resource_added_date(e['path'],e['h'],added_dates,indexed_at),id='github:'+e['path'],title=m['title']+(' - Answer Key'if m.get('isAnswer')else ''),publisher=m.get('publisher','Uncredited source'),publisherCategory=m.get('publisherCategory','Uncredited source'),resourceTypes=m.get('resourceTypes',['Worksheet']),reviewStatus=m.get('reviewStatus','Reviewed'),year=m.get('year','7–10'),years=m.get('years',[m.get('year','')]),area=m.get('area','Science'),subject=m.get('subject','Science'),pathway=m.get('pathway',''),unit=m.get('unit',''),strand=m.get('strand','Extra Worksheets'),topic=m.get('topic','Extra Worksheets'),supportingTopic=m.get('supportingTopic',''),collection=m.get('collection','extra'),description=m.get('description',''),keywords=kws,searchText=text[:60000],curriculumSource=m.get('curriculumSource',''),classificationNote=m.get('classificationNote',''),originalFilename=Path(m.get('originalPath',e['path'])).name,resourceType=m.get('resourceType','Worksheet'),worksheet=dict(name=m.get('downloadName',e['p'].name),url=url(e['p'])),answer=dict(name=answer['meta'].get('downloadName',answer['p'].name),url=url(answer['p']))if answer else None,source='github',_entry=e))
 def render(row):
  e=row.pop('_entry')
  if e['meta'].get('useOriginalPreview'):
   row['previewUrl']=url(e['p'])
   try:row['thumbnail']=original_pdf_thumbnail(e['p'],e['h'])
   except (OSError,subprocess.SubprocessError) as exc:
    thumbnail_failures.append(dict(path=e['path'],error=str(exc)))
   return row
  try:row.update(document_assets(e['p'],e['h']))
  except Exception as exc:
   failures.append(dict(path=e['path'],error=str(exc)))
   row['previewError']='Preview unavailable; the original document can still be downloaded.'
  return row
 # Separate office profiles permit parallel conversion without locking a shared process.
 with concurrent.futures.ThreadPoolExecutor(max_workers=4)as pool:rows=list(pool.map(render,rows))
 apply_catalogue_titles(rows)
 rows.sort(key=lambda r:(r['collection']=='extra',int(r['year'])if r['year'].isdigit()else 99,r['strand'],r['title'].lower()))
 OUTPUT.parent.mkdir(exist_ok=True,parents=True)
 if not failures:write_pages_config(rows,withheld)
 if not failures:dates_file.write_text(json.dumps(added_dates,indent=2,sort_keys=True)+'\n')
 OUTPUT.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
 (ROOT/'catalogue/preview-status.json').write_text(json.dumps(dict(worksheets=len(rows),linkedAnswerKeys=len(matched),failures=failures,thumbnailFailures=sorted(thumbnail_failures,key=lambda item:item["path"]),withheldFiles=len(withheld)),indent=2)+'\n')
 (ROOT/'catalogue/withheld-resources.json').write_text(json.dumps(dict(files=withheld),ensure_ascii=False,indent=2)+'\n')
 # Mark a batch complete only after every catalogue preview has validated.
 if not failures:
  progress_path=ROOT/'catalogue/upload-progress.json'
  if progress_path.exists():
   progress=json.loads(progress_path.read_text())
   completed={b['batch'] for b in progress.get('completedBatches',[])}
   for report_path in sorted((ROOT/'catalogue/batches').glob('batch-*.json')):
    report=json.loads(report_path.read_text())
    if report['batch'] in completed:continue
    previous=progress['catalogueCount']
    summary={k:report[k] for k in ('batch','processedFiles','includedFiles','excludedFiles')}
    summary.update(addedCatalogueEntries=len(rows)-previous,catalogueCount=len(rows))
    progress['completedBatches'].append(summary)
    progress['processedFiles']+=report['processedFiles']
    progress['remainingFiles']=max(0,progress['pendingAtStart']-progress['processedFiles'])
    progress['catalogueCount']=len(rows)
    report.update(summary,status='completed-preview-validated')
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    completed.add(report['batch'])
   progress_path.write_text(json.dumps(progress,indent=2)+'\n')
 print(f'Indexed {len(rows)} resources; linked {len(matched)} answer files; {len(failures)} preview failures')
 if failures:raise SystemExit('Preview failures recorded in catalogue/preview-status.json; fix before publishing')
if __name__=='__main__':main()


