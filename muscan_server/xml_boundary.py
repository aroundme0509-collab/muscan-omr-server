"""표준 스키마 검증과 위치 주석 제거. 음악 내용은 수정하지 않는다."""
from pathlib import Path
from lxml import etree as E
from .errors import Problem

class LocalSchema(E.Resolver):
    def __init__(self,root):self.root=Path(root)
    def resolve(self,url,pubid,context):
        name=url.replace('\\','/').rsplit('/',1)[-1]
        if name not in {'musicxml.xsd','xml.xsd','xlink.xsd'}:raise ValueError('스키마 외부 참조 차단')
        return self.resolve_filename(str(self.root/name),context)

class XmlBoundary:
    def __init__(self,root):
        parser=E.XMLParser(resolve_entities=False,load_dtd=False,no_network=True)
        parser.resolvers.add(LocalSchema(Path(root)/'schemas/musicxml-4.0'))
        self.schema=E.XMLSchema(E.parse(str(Path(root)/'schemas/musicxml-4.0/musicxml.xsd'),parser))
    def sanitize(self,data,max_bytes=16777216):
        if not data or len(data)>max_bytes:raise Problem('INVALID_ENGINE_OUTPUT')
        try:
            parser=E.XMLParser(resolve_entities=False,load_dtd=False,no_network=True,huge_tree=False)
            tree=E.fromstring(data,parser).getroottree();root=tree.getroot()
            if root.tag!='score-partwise':raise ValueError('형식 불일치')
            if tree.docinfo.internalDTD is not None and list(tree.docinfo.internalDTD.iterentities()):raise ValueError('엔티티 금지')
            if not root.findall('part/measure'):raise Problem('NO_SCORE')
            for node in list(root.xpath('//comment() | //processing-instruction()')):
                text=(node.text or '').lower()
                if isinstance(node,E._ProcessingInstruction)or'imgpos:'in text or not any(s in text for s in ('copyright','license')):
                    parent=node.getparent()
                    if parent is not None:parent.remove(node)
            if any(isinstance(n,E._Entity)for n in root.iter()):raise ValueError('엔티티 금지')
            # W3C MusicXML의 메타데이터 자식 순서만 직렬화한다. note/backup/forward의 순서는 보존한다.
            orders={
                'pitch':'step alter octave',
                'attributes':'footnote level divisions key time staves part-symbol instruments clef staff-details transpose for-part directive measure-style',
                'note':'grace cue chord pitch unpitched rest duration tie footnote level voice type dot accidental time-modification stem notehead notehead-text staff beam notations lyric play listen'}
            for node in root.iter():
                if node.tag not in orders:continue
                rank={name:i for i,name in enumerate(orders[node.tag].split())}
                children=list(node)
                if any(isinstance(c.tag,str)and c.tag not in rank for c in children):raise ValueError('미지원 요소')
                for child in sorted(children,key=lambda c:rank.get(c.tag,-1)):node.append(child)
            self.schema.assertValid(root)
            result=E.tostring(root,encoding='utf-8',xml_declaration=True)
            if len(result)>max_bytes:raise ValueError('결과 제한')
            return result
        except Problem:raise
        except (ValueError,E.LxmlError):raise Problem('INVALID_ENGINE_OUTPUT')from None
