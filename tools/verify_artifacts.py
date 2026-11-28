"""기존 PC·독립 CLI·HTTPS의 음악 내용과 기존 앱의 불변성을 확인한다."""
import hashlib,json,sys
from pathlib import Path
from lxml import etree as E
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from muscan_server.config import Settings
from muscan_server.engine import verify
from muscan_server.xml_boundary import XmlBoundary

def signature(data):
    root=E.fromstring(data,E.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,remove_comments=True))
    def node(n):return(n.tag,sorted(n.attrib.items()),(n.text or'').strip(),[node(c)for c in n if isinstance(c.tag,str)])
    orders={'pitch':'step alter octave','attributes':'footnote level divisions key time staves part-symbol instruments clef staff-details transpose for-part directive measure-style',
            'note':'grace cue chord pitch unpitched rest duration tie footnote level voice type dot accidental time-modification stem notehead notehead-text staff beam notations lyric play listen'}
    for n in root.iter():
        if n.tag in orders:
            rank={s:i for i,s in enumerate(orders[n.tag].split())}
            for c in sorted(list(n),key=lambda x:rank.get(x.tag,99)):n.append(c)
    return[node(p)for p in root.findall('part')]

def main():
    phase=ROOT.parent/'phase3';base=ROOT.parent.parent
    original=base/'480/results/480/sample-FaurReveSample/sample-FaurReveSample-p001.musicxml'
    raw=phase/'pc-independent/raw.musicxml';clean=phase/'pc-independent/result.musicxml';https=phase/'https/result.musicxml'
    previous=signature(original.read_bytes());fresh=signature(raw.read_bytes())
    assert previous==fresh,'기존 PC와 독립 CLI의 음악 내용 차이'
    assert fresh==signature(clean.read_bytes())==signature(https.read_bytes()),'직렬화/API 전달 중 음악 변경'
    root=E.fromstring(raw.read_bytes());notes=len(root.findall('.//note'));pitched=len(root.findall('.//note/pitch'))
    manifest=verify(Settings());protected=json.loads((ROOT.parent/'phase1/protected-files.json').read_bytes())
    changed=[name for name,h in protected.items()if hashlib.sha256((base/name).read_bytes()).hexdigest()!=h]
    assert not changed,changed
    sys.path.insert(0,str(ROOT.parent/'phase2/.validation-libs'))
    from jsonschema import Draft202012Validator,FormatChecker
    import yaml
    spec=yaml.safe_load((ROOT/'contracts/openapi.yaml').read_bytes());state=json.loads((phase/'https/result.json').read_bytes())['state']
    Draft202012Validator({'$ref':'#/components/schemas/Job','components':spec['components']},format_checker=FormatChecker()).validate(state)
    result={'passed':True,'sample':'FaurReveSample','parts':len(root.findall('part')),'notes_including_rests':notes,'pitched_notes':pitched,
            'existing_pc_vs_independent_cli_parts_exact':True,'raw_vs_serialized_music_exact':True,'cli_vs_https_music_exact':True,
            'https_response_matches_phase2_schema':True,'upstream_git_files_unmodified':len(manifest['source_sha256']),
            'model_hashes_verified':len(manifest['models']),'original_app_files_checked':len(protected),'changed_original_files':changed}
    (phase/'parity.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
