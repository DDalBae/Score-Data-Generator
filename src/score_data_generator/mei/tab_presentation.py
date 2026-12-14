"""Apply selected TAB sizing before native layout, retaining every carrier."""
def apply(root, score, engraving):
    policy = getattr(getattr(engraving, 'layout', None), 'page_layout', None)
    selection = getattr(policy, 'tab_presentation', None)
    if selection is None:
        return
    from score_data_generator.core.tablature import is_tab_view
    from score_data_generator.notation.tab_presentation import percentages
    if not is_tab_view(score):
        raise ValueError('TAB_PRESENTATION_REQUIRES_TAB_VIEW')
    from score_data_generator.notation.tab_presentation import validate_generic_context
    validate_generic_context(score, engraving)
    sizes = percentages(selection.as_mapping())
    definitions = [n for n in root.iter() if n.tag.rsplit('}', 1)[-1] == 'staffDef']
    if not definitions or any(n.get('notationtype') != 'tab.guitar' for n in definitions):
        raise ValueError('TAB_PRESENTATION_NATIVE_STAFF_DEFINITION')
    for node in definitions:
        node.set('scale', sizes['staff'])
    for node in root.iter():
        tag = node.tag.rsplit('}', 1)[-1]
        if tag == 'note' and 'tab.fret' in node.attrib or tag == 'tabDurSym':
            node.set('fontsize', sizes['fret'])
        elif tag in ('tempo', 'dynam'):
            node.set('fontsize', sizes['text'])
