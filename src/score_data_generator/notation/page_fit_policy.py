"""Closed print-fit selector and exact music-token comparator; native-free."""
from dataclasses import dataclass
from xml.etree import ElementTree as ET
from score_data_generator.contracts import canonical_sha256
POLICY="bounded-page-fit-v1"
@dataclass(frozen=True, slots=True)
class FitPolicy:
    candidates: tuple[tuple[int, str], ...]

    def validate(self):
        if (type(self.candidates) is not tuple or not 1 <= len(self.candidates) <= 3
                or any(type(c) is not tuple or len(c) != 2 or type(c[0]) is not int
                    or c[0] not in (3, 4, 5) or type(c[1]) is not str
                    or c[1] not in ('even', 'balanced_pressure') for c in self.candidates)
                or len(set(self.candidates)) != len(self.candidates)):
            raise ValueError('PAGE_FIT_CANDIDATES')

    def as_mapping(self):
        self.validate()
        return {'policy_id': POLICY, 'candidates': [dict(systems=n, packing=p) for n,p in self.candidates]}

    @classmethod
    def from_mapping(cls, value):
        if (type(value) is not dict or set(value) != {'policy_id','candidates'}
                or value['policy_id'] != POLICY or type(value['candidates']) is not list
                or any(type(c) is not dict or set(c) != {'systems','packing'} for c in value['candidates'])):
            raise ValueError('PAGE_FIT_FIELDS')
        result=cls(tuple((c['systems'],c['packing']) for c in value['candidates']))
        result.validate()
        return result


def parse_mei(mei):
    # Same bounded UTF-8/no-declaration boundary as the independent harmony reader.
    if (type(mei) is not bytes or not 0<len(mei)<=32*1024*1024 or b'\x00' in mei
        or b'<!DOCTYPE' in mei.upper() or b'<!ENTITY' in mei.upper()):
        raise ValueError('PAGE_FIT_MEI_BYTES_OR_DECLARATION')
    try:
        mei.decode('utf8')
        root=ET.fromstring(mei)
    except (UnicodeError,ET.ParseError) as exc:raise ValueError('PAGE_FIT_MEI_XML') from exc
    ns='{http://www.music-encoding.org/ns/mei}'
    if root.tag!=ns+'mei' or root.get('meiversion')!='5.0' or any(not isinstance(n.tag,str) or not n.tag.startswith(ns) for n in root.iter()):
        raise ValueError('PAGE_FIT_MEI_NAMESPACE')
    return root


def verify_mei_partition(mei, partition):
    root=parse_mei(mei);ns='{http://www.music-encoding.org/ns/mei}'
    sections=list(root.iter(ns+'section'))
    if len(sections)!=1:raise ValueError('PAGE_FIT_MEI_SECTION')
    lines=[[]]
    for node in sections[0]:
        if node.tag==ns+'pb':raise ValueError('PAGE_FIT_MEI_PAGE_BREAK')
        if node.tag==ns+'sb':
            if not lines[-1] or node.attrib or list(node):raise ValueError('PAGE_FIT_MEI_BREAK_POSITION')
            lines.append([])
        elif node.tag==ns+'measure':lines[-1].append(int(node.get('n','0')))
    if lines!=partition:raise ValueError('PAGE_FIT_MEI_PARTITION')
    if len(list(root.iter(ns+'sb')))!=len(lines)-1 or list(root.iter(ns+'pb')):
        raise ValueError('PAGE_FIT_MEI_NESTED_BREAK')


def _remove_verified_courtesy_pairs(root):
    """Ignore only exact display copies of a retained adjacent key change.

    The actual changed-bar pair and its semantic definition remain in the
    musical digest. The independent source/MEI reader also checks these owners;
    this comparator needs no source context to reject an unrelated keySig.
    """
    ns='{http://www.music-encoding.org/ns/mei}'
    xid='{http://www.w3.org/XML/1998/namespace}id'
    suffix='_courtesy_cancellation'
    nodes=list(root.iter())
    courtesy=[node for node in nodes if node.tag==ns+'keySig'
        and node.get(xid,'').endswith((suffix,suffix+'_restore'))]
    if not courtesy:
        return
    def require(ok):
        if not ok:raise ValueError('PAGE_FIT_COURTESY_KEY_BINDING')
    parents={child:parent for parent in nodes for child in parent}
    positions={node:i for i,node in enumerate(nodes)}
    identities={node.get(xid):node for node in nodes if node.get(xid) is not None}
    require(len(identities)==sum(node.get(xid) is not None for node in nodes))
    measures=[node for node in nodes if node.tag==ns+'measure']
    remove=set()
    contexts=set()
    for natural in courtesy:
        identity=natural.get(xid)
        if identity.endswith('_restore'):
            continue
        state_id=identity[:-len(suffix)]
        require(bool(state_id))
        restore=identities.get(identity+'_restore')
        layer=parents.get(natural);staff=parents.get(layer);measure=parents.get(staff)
        require(layer is not None and layer.tag==ns+'layer' and staff is not None
            and staff.tag==ns+'staff' and measure is not None and measure.tag==ns+'measure'
            and list(layer)[-2:]==[natural,restore])
        index=measures.index(measure)
        require(index+1<len(measures))
        following=measures[index+1]
        try:
            number=int(measure.get('n',''));next_number=int(following.get('n',''))
            layer_numbers=[int(child.get('n','')) for child in staff if child.tag==ns+'layer']
            layer_number=int(layer.get('n',''))
        except ValueError as exc:
            raise ValueError('PAGE_FIT_COURTESY_KEY_BINDING') from exc
        covered = 2 if len(list(measure.iter(ns+'mRpt2')))==1 else 1
        require(number>0 and next_number==number+covered and layer_numbers
            and layer_number==min(layer_numbers))
        after_measure=max(positions[child] for child in measure.iter())+1
        boundary=nodes[after_measure:positions[following]]
        breaks=[child for child in boundary if child.tag in (ns+'sb',ns+'pb')]
        require(len(breaks)==1 and not breaks[0].attrib and not list(breaks[0])
            and not (breaks[0].text or '').strip())
        actual=identities.get(state_id+'_cancellation')
        actual_restore=identities.get(state_id+'_cancellation_restore')
        actual_layer=parents.get(actual);actual_staff=parents.get(actual_layer)
        require(actual is not None and actual_layer is not None and actual_layer.tag==ns+'layer'
            and actual_staff is not None and actual_staff.tag==ns+'staff'
            and parents.get(actual_staff) is following and actual_staff.get('n')==staff.get('n')
            and actual_layer.get('n')==layer.get('n') and list(actual_layer)[:2]==[actual,actual_restore])
        require(actual.tag==ns+'keySig' and actual.attrib=={xid:state_id+'_cancellation'}
            and list(actual) and not (actual.text or '').strip())
        steps=[]
        for accidental in actual:
            step=accidental.get('pname','')
            require(accidental.tag==ns+'keyAccid' and set(accidental.attrib)=={xid,'pname','oct','accid'}
                and step in tuple('cdefgab') and accidental.get(xid)==state_id+'_cancellation_'+step
                and accidental.get('accid')=='n' and not list(accidental)
                and not (accidental.text or '').strip())
            steps.append(step)
        require(len(set(steps))==len(steps) and actual_restore is not None
            and actual_restore.tag==ns+'keySig' and set(actual_restore.attrib)=={xid,'sig','mode','visible'}
            and not list(actual_restore) and not (actual_restore.text or '').strip())
        signature=actual_restore.get('sig');mode=actual_restore.get('mode')
        require(signature in ('0',*(str(n)+sign for n in range(1,8) for sign in ('s','f')))
            and mode in ('major','minor')
            and actual_restore.get('visible')==('false' if signature=='0' else 'true'))
        suppressed=identities.get(state_id+'_automatic_key_suppressed')
        definition=parents.get(suppressed)
        require(suppressed is not None and suppressed.tag==ns+'keySig'
            and suppressed.attrib=={xid:state_id+'_automatic_key_suppressed',
                'sig':signature,'mode':mode,'visible':'false'} and not list(suppressed)
            and definition is not None and definition.tag==ns+'staffDef'
            and definition.get(xid)==state_id and definition.get('n')==staff.get('n')
            and definition in boundary)
        context = identities.get(state_id + '_courtesy_key_clef')
        if context is not None:
            require(context.tag == ns+'clef' and context.attrib == {
                xid: state_id+'_courtesy_key_clef', 'shape': definition.get('clef.shape'),
                'line': definition.get('clef.line'), 'visible': 'false',
                'type': 'courtesy-key-context', 'corresp': '#'+state_id}
                and not list(context) and not (context.text or '').strip()
                and list(layer)[-3:] == [context, natural, restore])
            contexts.add(context)
        def copy_token(node,old,new):
            attrs=dict(node.attrib)
            if xid in attrs:
                require(attrs[xid].startswith(old))
                attrs[xid]=new+attrs[xid][len(old):]
            return [node.tag,sorted(attrs.items()),(node.text or '').strip(),
                [copy_token(child,old,new) for child in node]]
        require(copy_token(natural,identity,state_id+'_cancellation')==
            copy_token(actual,state_id+'_cancellation',state_id+'_cancellation'))
        require(restore is not None and copy_token(restore,identity,state_id+'_cancellation')==
            copy_token(actual_restore,state_id+'_cancellation',state_id+'_cancellation'))
        remove.update((natural,restore))
    require(remove==set(courtesy))
    require(contexts == {n for n in nodes if n.get('type') == 'courtesy-key-context'
        or n.get(xid, '').endswith('_courtesy_key_clef')})
    for node in remove | contexts:
        parents[node].remove(node)


def _remove_verified_display_numbers(root):
    """System-start numbers copy the retained measure label, not musical time."""
    ns='{http://www.music-encoding.org/ns/mei}'
    xid='{http://www.w3.org/XML/1998/namespace}id'
    seen=set()
    for section in root.iter(ns+'section'):
        start=True
        for measure in section:
            if measure.tag in (ns+'sb',ns+'pb'):
                start=True
                continue
            if measure.tag!=ns+'measure':
                continue
            copies=[n for n in measure if n.tag==ns+'mNum']
            required=start and measure.get('n')!='1' and measure.get('label') not in (None,measure.get('n'))
            if len(copies)!=int(required):
                raise ValueError('PAGE_FIT_DISPLAY_NUMBER_BINDING')
            if copies:
                node=copies[0]
                if (not measure.get(xid) or node.attrib!={xid:measure.get(xid)+'_number','fontstyle':'italic'}
                        or list(node) or (node.text or '')!=measure.get('label')
                        or list(measure)[0] is not node):
                    raise ValueError('PAGE_FIT_DISPLAY_NUMBER_BINDING')
                seen.add(node);measure.remove(node)
            start=False
    if list(root.iter(ns+'mNum')):
        # Nonmusical time-domain carriers have a different contract and stay
        # outside this bounded document comparator.
        raise ValueError('PAGE_FIT_DISPLAY_NUMBER_BINDING')


def music_tokens(mei):
    root=parse_mei(mei)
    _remove_verified_courtesy_pairs(root)
    _remove_verified_display_numbers(root)
    for parent in root.iter():
        for child in list(parent):
            if child.tag in ('{http://www.music-encoding.org/ns/mei}sb','{http://www.music-encoding.org/ns/mei}pb'):
                if child.attrib or list(child) or child.text and child.text.strip():
                    raise ValueError('PAGE_FIT_NONEMPTY_BREAK_TOKEN')
                parent.remove(child)
    def token(node):
        return [node.tag,sorted(node.attrib.items()),(node.text or '').strip(),[token(c) for c in node]]
    return canonical_sha256(token(root))


def verify_document_partition(mei, partition, page_numbers, *, printed_tokens=None):
    root=parse_mei(mei);ns='{http://www.music-encoding.org/ns/mei}'
    sections=list(root.iter(ns+'section'))
    if len(sections)!=1:raise ValueError('DOCUMENT_CONTEXT_MEI_SECTION')
    lines=[[]];pages=[1]
    for node in sections[0]:
        if node.tag in (ns+'pb',ns+'sb'):
            if not lines[-1] or node.attrib or list(node):raise ValueError('DOCUMENT_CONTEXT_MEI_BREAK_POSITION')
            lines.append([]);pages.append(pages[-1]+(node.tag==ns+'pb'))
        elif node.tag==ns+'measure':lines[-1].append(int(node.get('n','0')))
    if printed_tokens is not None:
        ranges=[t['source_measure_numbers'] for t in printed_tokens]
        if [n for r in ranges for n in r]!=[n for r in partition for n in r]:raise ValueError('DOCUMENT_CONTEXT_MEI_TOKEN_COVERAGE')
        if any(not any(set(r)<=set(line) for line in partition) for r in ranges):raise ValueError('DOCUMENT_CONTEXT_MEI_TOKEN_SPLIT')
        starts={r[0] for r in ranges};partition=[[n for n in line if n in starts] for line in partition]
    if lines!=partition or pages!=page_numbers:raise ValueError('DOCUMENT_CONTEXT_MEI_PARTITION')
    if len(list(root.iter(ns+'sb')))+len(list(root.iter(ns+'pb')))!=len(lines)-1:
        raise ValueError('DOCUMENT_CONTEXT_MEI_NESTED_BREAK')


def verify_music_mei(original, candidate):
    digest=music_tokens(original)
    if digest!=music_tokens(candidate):raise ValueError('PAGE_FIT_CHANGED_MUSIC_TOKENS')
    return digest

