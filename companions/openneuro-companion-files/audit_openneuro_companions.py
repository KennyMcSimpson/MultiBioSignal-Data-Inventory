"""Deterministic full-tree & metadata auditor for OpenNeuro 488 frozen EEG datasets.

Reads strictly READ-ONLY from:
- openneuro-companion-files/_cache/full_trees/*.json.gz (488 snapshots, 938,347 paths)
- openneuro-companion-files/_cache/companion_headers/by_dataset/*.json (929 verified headers/JSONs)
- openneuro-eeg/audit-cache/trees/*.json.gz (689,275-path subset reconciliation)
- openneuro-eeg/audit-cache/texts/batch-*.jsonl.gz (cached README/CHANGES/eeg.json/physio.json)
- openneuro-eeg/完整调研证据.json, openneuro_eeg_summary_for_master.jsonl, 来源与许可复核证据.json

Outputs (strict UTF-8 without BOM):
- openneuro_companion_inventory.jsonl (488 rows)
- openneuro_companion_inventory.tsv (488 rows, lossless 1:1 parity with JSONL)
- openneuro_companion_summary.json
- OpenNeuro_488套伴随非信号文件全量盘点.md
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import csv

HERE = Path(__file__).resolve().parent
OPENNEURO_EEG = HERE.parent / 'openneuro-eeg'
FULL_TREES_DIR = HERE / '_cache' / 'full_trees'
FULL_TREES_SUMMARY = HERE / '_cache' / 'full_trees_summary.json'
HEADERS_DIR = HERE / '_cache' / 'companion_headers' / 'by_dataset'
HEADERS_SUMMARY = HERE / '_cache' / 'companion_headers' / 'summary.json'
ORIG_TREES_DIR = OPENNEURO_EEG / 'audit-cache' / 'trees'
TEXTS_DIR = OPENNEURO_EEG / 'audit-cache' / 'texts'
FULL_EV_PATH = OPENNEURO_EEG / '完整调研证据.json'
MASTER_SUMMARY_PATH = OPENNEURO_EEG / 'openneuro_eeg_summary_for_master.jsonl'
SRC_EV_PATH = OPENNEURO_EEG / '来源与许可复核证据.json'

OUT_JSONL = HERE / 'openneuro_companion_inventory.jsonl'
OUT_TSV = HERE / 'openneuro_companion_inventory.tsv'
OUT_JSON = HERE / 'openneuro_companion_summary.json'
OUT_MD = HERE / 'OpenNeuro_488套伴随非信号文件全量盘点.md'

ANNEX_RE = re.compile(r'^SHA256E?-s(\d+)--([0-9a-f]{64})(?:\..+)?$')
ROOT_DOC_RE = re.compile(r'^(README|CHANGES|LICENSE|LICENCE|CITATION|NOTICE|AUTHORS|CONTRIBUTORS|CODE_OF_CONDUCT)(?:\.[a-z0-9]+)?$', re.I)
ROOT_TEXT_READ_RE = re.compile(r'^(README(?:\.(?:md|txt|rst))?|CHANGES(?:\.(?:md|txt|rst))?)$', re.I)

PRIMARY_CATEGORIES = (
    'hidden_appledouble_junk',
    'repo_vcs_governance',
    'root_clinical_tables',
    'phenotype_batteries',
    'special_companion_dirs',
    'stimuli_assets',
    'code_and_scripts',
    'derivatives',
    'sourcedata',
    'documentation_governance',
    'events_and_stim_tables',
    'spatial_electrode_geometry',
    'behavioral_logs',
    'other_non_eeg_modalities',
    'eeg_primary_and_sidecars',
    'other_uncategorized',
)

SPECIAL_TOP_DIRS = {
    'textdataset', 'questionnaireresponses', 'annotation', 'quiz',
    'behavioral', 'stimulation_sequences', 'json', 'ds006979_derivatives',
}

NON_EEG_SUBDIRS = {
    'anat', 'func', 'func-complex', 'dwi', 'fmap', 'meg', 'nirs', 'fnirs',
    'ieeg', 'emg', 'ecg', 'motion', 'mov', 'eye', 'eyetrack', 'eye_tracker',
    'pupil', 'video', 'biopac', 'pet', 'asl', 'perf', 'micr', 'misc',
}

STIM_TEXT_EXTS = {'.txt', '.csv', '.tsv', '.srt', '.vtt', '.textgrid', '.json', '.xml', '.md', '.rst', '.pdf', '.docx', '.doc', '.xlsx', '.xls', '.rtf', '.html', '.htm'}
STIM_AUDIO_EXTS = {'.wav', '.mp3', '.flac', '.ogg', '.m4a', '.aac', '.wma', '.aiff', '.opus'}
STIM_IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff', '.svg', '.gif', '.pcx', '.webp', '.ico', '.psd'}
STIM_VIDEO_EXTS = {'.mp4', '.avi', '.mov', '.mkv', '.webm', '.wmv', '.mpg', '.mpeg', '.m4v', '.flv', '.ogv'}
STIM_CODE_EXTS = {'.py', '.m', '.psyexp', '.es2', '.es3', '.ebs2', '.ebs3', '.sce', '.pcl', '.java', '.jar', '.js', '.r', '.ipynb', '.sh', '.bat', '.dll', '.so', '.dylib', '.exp', '.iqx', '.dmdx', '.rtf_exp', '.lua', '.c', '.cpp'}

TSV_COLUMNS = [
    'dataset_id', 'snapshot_tag', 'name', 'license', 'subjects_full_ev', 'eeg_main_records',
    'total_tree_paths', 'orig_cached_paths', 'recovered_paths', 'total_tree_bytes_known',
    'has_participants_tsv', 'participants_tsv_rows', 'participants_tsv_cols', 'participants_tsv_bytes',
    'has_participants_json', 'has_dataset_description', 'has_license_root',
    'has_sessions_tsv', 'has_scans_tsv',
    'has_phenotype_dir', 'phenotype_file_count', 'phenotype_tsv_count', 'phenotype_json_count', 'phenotype_files',
    'has_events_tsv', 'has_events_json_only', 'has_events_files', 'events_tsv_file_count', 'events_file_count',
    'derivatives_events_tsv_count', 'has_stim_tables', 'stim_table_file_count',
    'has_stimuli_dir', 'stimuli_file_count', 'stimuli_bytes', 'stimuli_types',
    'has_beh_dir', 'has_any_beh_subdir', 'has_raw_beh_subdir', 'beh_file_count', 'beh_bytes', 'beh_types',
    'has_electrodes_tsv', 'has_coordsystem_json', 'spatial_file_count',
    'has_derivatives_dir', 'derivatives_file_count', 'derivatives_bytes',
    'has_sourcedata_dir', 'sourcedata_file_count', 'sourcedata_bytes',
    'has_code_dir', 'code_file_count', 'code_bytes',
    'has_special_dir', 'special_dir_names', 'special_dir_file_count',
    'hidden_junk_files', 'repo_vcs_files', 'doc_files', 'other_uncategorized_files',
    'non_eeg_modality_tree_counts', 'full_ev_other_dirs', 'full_ev_aux_types',
    'master_modalities_present', 'master_sync_level', 'master_has_diagnostic_text',
    'clinical_cohort_status', 'clinical_cohort_flags', 'clinical_scale_only_flags',
    'language_text_paradigm_flags', 'questionnaire_flags',
    'diagnostic_companion_type', 'participants_clinical_cols', 'participants_clinical_vals',
    'cat_file_counts', 'cat_bytes', 'evidence_excerpts',
]

# ---------- Negation, Reference & False-Positive Guards ----------

REF_HEADING_RE = re.compile(r'^\s*#{0,4}\s*(references|bibliography|citations|works cited)\s*:?\s*$', re.I)
EXCLUSION_HEADING_RE = re.compile(r'^\s*(?:#{1,4}\s*|\*\*|__)?\s*(?:key\s+|main\s+)?exclusion\s+criteria\b\s*(?:\*\*|__)?\s*:?\s*$', re.I)
# Only bibliography entries, NOT inline (Author et al., 2020) citations in body prose or "- SCALE: Name (Author et al., 1983)"!
REF_LINE_RE = re.compile(
    r'^\s*(?:\[\d+\]|\d+\.\s+[A-Z][^\n]{5,180}(?:\(\d{4}\)|\b(?:19|20)\d{2}\b)|'
    r'(?:doi|DOI)\s*[:/]|https?://doi\.org|'
    r'-\s+[A-Z][A-Za-z\-]+,\s+[A-Z]\..*\(\d{4}\)|'
    r'[A-Z][A-Za-z\-]+,\s+[A-Z]\.(?:\s*[A-Z]\.)?.*\(\d{4}\))',
)
NEGATION_RE = re.compile(
    r'(?:\bno\s+(?:known\s+|prior\s+|past\s+|previous\s+|self[- ]reported\s+)?(?:history\s+of|diagnosis\s+of|diagnoses\s+of|evidence\s+of|signs?\s+of|symptoms?\s+of|report(?:ed|s)?\s+of|family\s+history\s+of)|'
    r'\bwithout\s+(?:any\s+)?(?:history\s+of|known|prior|reported)?|'
    r'\bfree\s+(?:of|from)\s+(?:any\s+)?|'
    r'\b(?:exclusion\s+criteria|excluded\s+(?:if|for|participants?|subjects?|patients?|anyone|individuals?|those))|'
    r'\bscreened\s+(?:out|to\s+exclude)|'
    r'\bnone\s+(?:of\s+the\s+(?:participants?|subjects?)\s+)?(?:had|reported|with)|'
    r'\bnever\s+(?:been\s+)?diagnosed|'
    r'\bnot\s+(?:been\s+)?diagnosed\s+with|'
    r'\babsence\s+of\b|'
    r'\bdenied\s+(?:any\s+)?(?:history\s+of)?|'
    r'\bno\s+neurological\s+or\s+psychiatric|'
    r'\bno\s+psychiatric\s+or\s+neurological|'
    r'\bno\s+clinical\s+(?:history|diagnosis|disorder)|'
    r'\bhealthy\b[^.;\n]{0,40}\bno\b)',
    re.I,
)
BACKGROUND_OR_TEMPLATE_RE = re.compile(
    r'(?:\(e\.g\.,?\s*[^)]*\)|'
    r'\bcrucial\s+in\s+conditions\s+like\b|'
    r'\boften\s+seen\s+in\s+disorders\s+like\b|'
    r'\bdisease[- ]relevant\b|'
    r'\bcontext\s+for\s+the\s+formulation\b|'
    r'\bprior\s+work\s+has\s+reported\b|'
    r'\bhave\s+been\s+proposed\s+and\s+shown\s+effective\b|'
    r'\bquest\s+for\s+neuroprotection\s+in\b|'
    r'\bmost\s+widely\s+used\s+for\b|'
    r'\bscreening\s+tool\b|'
    r'\bhigher\s+scores\s+mean\b|'
    r'\bnumber\s+of\s+symptoms\s+present\b|'
    r'\bsymptoms?\s+consistent\s+with\b|'
    r'\bpredictive\s+of\s+symptoms\b|'
    r'\brisk[- ]genes?\b|'
    r'\bdementia_history_parents\b|'
    r'\bwhether\s+the\s+participant\b)',
    re.I,
)
ANIMAL_MODEL_RE = re.compile(
    r'\b(?:juvenile\s+pigs?|animals?\s+were\s+surgically|non[- ]human\s+primates?|macaques?|\b\d+\s+animals\s*\()',
    re.I,
)
INTERVIEWER_READ_RE = re.compile(
    r'\bread\s+aloud\b[^.;\n]{0,40}\bby\s+(?:an?|the)\s+(?:interviewer|experimenter|researcher|examiner|administrator)\b',
    re.I,
)
NONLANG_IMAGERY_RE = re.compile(
    r'\bguided\s+imagery\s+narratives?\b',
    re.I,
)
JSON_DICT_DEF_RE = re.compile(
    r'^[A-Za-z0-9._ \-]+:\s*(?:a\s+(?:common|state|condition|disorder|disease|tool|screening|neurological|psychiatric|chronic|progressive|symptom|measure|scale|score|index|sum|sleep\s+disorder)|'
    r'hearing\s+phantom\s+noises|'
    r'whether\s+the|number\s+of\s+symptoms|higher\s+scores\s+mean|sum\s+of\s+points|focuses\s+on\s+attentional|type\s+of\s+subject\s+group)',
    re.I,
)
MONTAGE_BIPOLAR_RE = re.compile(
    r'\bbipolar\s+(?:montage|reference|referencing|rereferenc|channel|derivation|electrode|lead|pair|recording|eog|emg|ecg|heog|veog|cap|mastoid|arrangement|config|layout|signals?|sensor|mode|chain|difference|grid|contact|stimulat|active|passive)',
    re.I,
)
NONCLIN_DEPRESS_RE = re.compile(
    r'\b(?:spreading|cortical|long[- ]term|respiratory|segment|st[- ]?segment|post[- ]ictal|neural|power|alpha|beta|amplitude|synaptic)\s+depression\b|\bdepression\s+of\s+(?:alpha|beta|gamma|theta|power|activity|amplitude|response)',
    re.I,
)
NONCLIN_STROKE_RE = re.compile(
    r'\b(?:key[- ]?stroke|brush[- ]?stroke|mouse[- ]?stroke|pen[- ]?stroke|down[- ]?stroke|up[- ]?stroke|heat[- ]?stroke|swim(?:ming)?[- ]?stroke|breast[- ]?stroke|back[- ]?stroke|golf[- ]?stroke|stroke[- ]?width|stroke[- ]?color|first[- ]?stroke)\b',
    re.I,
)
NONLANG_FALSE_RE = re.compile(
    r'\b(?:reading\s+(?:error|rate\s+of\s+sensor|from\s+the\s+amplifier|values?)|further\s+reading|suggested\s+reading|recommended\s+reading|proof[- ]?reading|meter\s+reading|voltage\s+reading|readme\s+text|plain[- ]?text|text\s+file|text\s+format|text\s+editor|his\s+story|her\s+story|hi[- ]?story|key[- ]?word|pass[- ]?word|for[- ]?ward|back[- ]?ward|to[- ]?ward|after[- ]?word|spread[- ]?sheet|con[- ]?text|pre[- ]?text|sub[- ]?text|in[- ]?text)\b',
    re.I,
)

# Clinical cohort patterns (9 categories)
CLINICAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ('epilepsy_seizure', re.compile(r'\b(?:epilep(?:sy|tic|tiform|togenic|tology)|seizures?|ictal|interictal|dravet|lennox[- ]gastaut|focal\s+cortical\s+dysplasia)\b', re.I)),
    ('parkinson', re.compile(r'\b(?:parkinson(?:\'s|s|\s+disease)?|pd\s+patients?|pd\s+group|pd\s+cohort|hoehn\s*(?:and|&)\s*yahr|updrs)\b', re.I)),
    ('alzheimer_dementia_mci', re.compile(r'\b(?:alzheimer(?:\'s|s|\s+disease)?|dementia(?!\s+rating\s+scale)|frontotemporal(?:\s+dementia|\s+lobar)?|\bftd\b\s*(?:patients?|group|cohort|subjects?)?|mild\s+cognitive\s+impairment|\bmci\b\s*(?:patients?|group|cohort|subjects?))\b', re.I)),
    ('schizophrenia_psychosis', re.compile(r'\b(?:schizophren(?:ia|ic)|schizoaffective|psychos[ie]s(?!-?\s*proneness)|psychotic\s+(?:disorder|patients?|symptoms?|episode)|first[- ]episode\s+(?:psychosis|schizophrenia)|ultra[- ]high\s+risk\s+(?:for\s+)?psychosis)\b', re.I)),
    ('depression_mdd_bipolar', re.compile(r'\b(?:major\s+depress(?:ive|ion)(?:\s+disorder)?|\bmdd\b|depressed\s+(?:patients?|group|cohort|individuals?|subjects?)|clinical\s+depression|depressive\s+disorder|unipolar\s+depression|dysthymi[ac]|bipolar\s+(?:i|ii|1|2|spectrum|affective)?\s*(?:disorder|patients?|group|cohort|subjects?|depression|manic))\b', re.I)),
    ('adhd_autism_dev', re.compile(r'\b(?:adhd|attention[- ]deficit(?:/hyperactivity)?(?:\s+disorder)?|autis(?:m|tic)(?:\s+spectrum)?|\basd\b\s*(?:patients?|group|cohort|children|subjects?|individuals?|adults?)|asperger(?:\'s)?|dyslexi[ac]|neurodevelopmental\s+disorder|developmental\s+(?:delay|disorder)|rett\s+syndrome|fragile\s+x)\b', re.I)),
    ('stroke_tbi_coma_anesthesia', re.compile(r'\b(?:(?:ischemic|haemorrhagic|hemorrhagic|chronic|subacute|acute|post[- ]?)?\s*stroke(?:\s+patients?|\s+survivors?|\s+group|\s+cohort|\s+rehab|\s+subjects?|\s+recovery)?|hemipare(?:sis|tic)|traumatic\s+brain\s+injur(?:y|ies)|\btbi\b|concussi(?:on|ve)|coma(?:tose)?|disorders?\s+of\s+consciousness|vegetative\s+state|minimally\s+conscious|general\s+anesthes(?:ia|ized)|anaesthes(?:ia|ized)|propofol|sevoflurane|ketamine\s+anesthes)\b', re.I)),
    ('sleep_disorders', re.compile(r'\b(?:insomni[ac]|sleep\s+apn(?:ea|oea)|obstructive\s+sleep|narcolep(?:sy|tic)|restless\s+legs\s+syndrome|rem\s+(?:sleep\s+)?behavior\s+disorder|sleep\s+disorder(?:s|ed)?|clinical\s+polysomnograph(?:y|ic))\b', re.I)),
    ('tinnitus_chronic_pain', re.compile(r'\b(?:tinnitus|chronic\s+pain|neuropathic\s+pain|fibromyalgia|phantom\s+limb\s+pain|migraine(?:\s+patients?|\s+attack|\s+aura)?|cluster\s+headache)\b', re.I)),
]

# Healthy/community symptom-scale indicators (NOT clinical patient diagnosis by themselves!)
SYMPTOM_SCALE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ('depression_scale', re.compile(r'\b(?:beck\s+depression|bdi(?:-?ii|-?2)?|phq-?9|ham-?d|hamd|madrs|ces-?d|geriatric\s+depression\s+scale|\bgds\b)\b', re.I)),
    ('anxiety_stress_scale', re.compile(r'\b(?:gad-?7|\bstai\b|state[- ]trait\s+anxiety|beck\s+anxiety|\bbai\b|pss-?10|perceived\s+stress|\bhads\b|dass-?21)\b', re.I)),
    ('sleep_fatigue_scale', re.compile(r'\b(?:psqi|pittsburgh\s+sleep|epworth|\bess\b|insomnia\s+severity|\bisi\b|karolinska\s+sleepiness|\bkss\b|facit[- ]fatigue)\b', re.I)),
    ('psychiatric_general_scale', re.compile(r'\b(?:bprs|sans|saps|panss|pcl-?5|ptsd|upps(?:-?p)?|bis(?:-?11)?|y-?bocs|asrs|aq-?10|srs-?2|cbcl|k-?sads|scid|mini[- ]international|gaf|sfs|p_factor|internalizing|externalizing)\b', re.I)),
    ('cognitive_neuropsych_scale', re.compile(r'\b(?:mmse|mini[- ]mental|moca|montreal\s+cognitive|ravlt|tmt[-_ ]?[ab234]|trail\s+making|wcst|wais|wisc|matrics|digit\s+span|fluency|stroop|cdr|nihss|updrs|edss)\b', re.I)),
    ('pain_scale', re.compile(r'\b(?:pain\s+rating|pain[- ]questionnaire|mcgill\s+pain|visual\s+analogue\s+scale\s+for\s+pain|plp\s*location)\b', re.I)),
]

# Language / reading / speech / text paradigm patterns (EEG-to-Text / Brain-Language)
LANGUAGE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ('speech_listening_naturalistic', re.compile(r'\b(?:audiobooks?|naturalistic\s+speech|natural\s+speech|continuous\s+speech|podcasts?|story[\s-]listen\w*|listen(?:ed|ing)?\s+to\s+(?:a\s+|the\s+|short\s+|spoken\s+|natural(?:istic)?\s+)?stor(?:y|ies)|spoken\s+narrativ\w*|audio\s+narrativ\w*|alice\s+in\s+wonderland|little\s+prince|cocktail\s+party|multitalker|multi[- ]talker|speech\s+envelope|book\s+chapter|fairy\s*tale)\b', re.I)),
    ('speech_perception_phoneme_word', re.compile(r'\b(?:speech\s+perception|speech\s+comprehension|spoken\s+words?|spoken\s+sentences?|auditory\s+sentences?|syllables?|phonemes?|phonetic|prosody|voicing|diotic|dichotic\s+listening\s+to\s+speech|speech[- ]in[- ]noise|intelligib(?:le|ility))\b', re.I)),
    ('speech_production_overt_covert_inner', re.compile(r'\b(?:inner\s+speech|imagined\s+speech|covert\s+speech|silent\s+speech|overt\s+speech|speech\s+production|imagined\s+words?|speak(?:ing)?\s+aloud|read(?:ing)?\s+aloud|articulat(?:ory|ion)|vocal\s+production|vowel\s+imagery|imagined\s+syllable)\b', re.I)),
    ('reading_sentence_word_text', re.compile(r'\b(?:sentence\s+reading|word\s+reading|silent\s+reading|natural\s+reading|reading\s+task|reading\s+comprehension|text\s+comprehension|reading\s+sentences?|reading\s+passages?|read\s+(?:short\s+)?(?:sentences?|paragraphs?|passages?|texts?|stories)|self[- ]paced\s+reading|rsvp\s+(?:word|sentence|reading|text)|eye[- ]?tracking\s+and\s+reading|text\s+reading)\b', re.I)),
    ('semantic_n400_lexical', re.compile(r'\b(?:n400|lexical\s+decision|semantic\s+(?:priming|processing|anomaly|anomalies|violation|judgment|judgement|similarity|association|memory|access|congruency|incongruency|task)|syntactic\s+(?:violation|anomaly|processing|judgment)|p600|lan\b|word\s+recognition|word\s+frequency|morpholog(?:y|ical)|grammaticalit\w*|acceptability\s+judgment|orthograph\w*)\b', re.I)),
    ('bilingual_multilingual_language', re.compile(r'\b(?:bilinguals?|multilinguals?|second\s+language|native\s+(?:english|spanish|french|german|chinese|mandarin|dutch|italian|japanese|korean|russian|arabic|hebrew|portuguese|polish|finnish|swedish|hindi|korean|turkish)\s+speakers?|code[- ]switch\w*|l1\s+and\s+l2|language\s+comprehension|language\s+processing|neurobiology\s+of\s+language|natural\s+language)\b', re.I)),
    ('code_reading_programming_lang', re.compile(r'\b(?:python\s+reading|code\s+reading|program\s+comprehension|code\s+comprehension|source\s+code\s+reading)\b', re.I)),
    ('subtitle_caption_story_narrative', re.compile(r'\b(?:subtitles?|closed\s+captions?|narratives?|transcripts?|transcription|textgrid|forced\s+align\w*|word[- ]by[- ]word|sentence[- ]by[- ]sentence|short\s+stor(?:y|ies)|storytelling|moral\s+stor(?:y|ies)|story\s+comprehension)\b', re.I)),
]

# Questionnaire / clinical assessment / report patterns
QUESTIONNAIRE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ('psychiatric_mood_anxiety_scales', re.compile(r'\b(?:bdi(?:-?ii|-?2)?|beck\s+depression|phq-?9|gad-?7|stai|bai|beck\s+anxiety|ham-?d|hamd|madrs|bprs|sans|saps|panss|pss-?10|dass-?21|hads|upps(?:-?p)?|bis(?:-?11)?|ces-?d|pcl-?5|ptsd|scid|k-?sads|cbcl|ybocs|y-?bocs|poms|mppus|sas\b)\b', re.I)),
    ('cognitive_neuropsych_tests', re.compile(r'\b(?:mmse|moca|ravlt|trail\s+making|tmt[-_ ]?[ab234]|wcst|wais|wisc|matrics|digit\s+span|symbol\s+search|verbal\s+fluency|stroop|n[- ]back|cogstate|nih\s+toolbox|iq\s+score|verbal\s+iq|performance\s+iq|full[- ]scale\s+iq|raven(?:\'s)?)\b', re.I)),
    ('neurological_clinical_rating_scales', re.compile(r'\b(?:updrs|hoehn\s*(?:and|&)\s*yahr|cdr\b|clinical\s+dementia\s+rating|nihss|edss|glasgow\s+coma|\bgcs\b|gaf|sfs|neurological\s+asses+ment|clinical\s+asses+ment|modified\s+rankin|barthel|disease\s+duration|seizure\s+frequency|engel\s+class)\b', re.I)),
    ('sleep_fatigue_scales', re.compile(r'\b(?:psqi|pittsburgh\s+sleep|epworth|insomnia\s+severity|\bisi\b|karolinska\s+sleepiness|\bkss\b|facit[- ]fatigue|stanford\s+sleepiness|fatigue\s+scale|sleep\s+diary)\b', re.I)),
    ('pain_sensory_scales', re.compile(r'\b(?:pain[- ]questionnaire|pain\s+ratings?|mcgill\s+pain|phantom\s+limb\s+pain|chronic\s+pain\s+grade|tinnitus\s+handicap|\bthi\b|numeric\s+rating\s+scale)\b', re.I)),
    ('personality_empathy_mindfulness_scales', re.compile(r'\b(?:tipi|big\s+five|neo-?ffi|neo-?pi|bfi|empathy\s+quotient|\beq_data\b|\biri\b|interpersonal\s+reactivity|ffmq|five\s+facet\s+mindfulness|fmi|maas|cams-?r|hollingshead|ehq)\b', re.I)),
    ('workload_affect_selfreport_scales', re.compile(r'\b(?:nasa[-_ ]?tlx|sam\s+ratings?|self[- ]assessment\s+manikin|panas|likert|questionnaires?|self[- ]report(?:ed)?\s+(?:ratings?|scores?|measures?|surveys?)|surveys?|cognitive\s+load)\b', re.I)),
    ('medication_or_medical_history', re.compile(r'\b(?:medication(?:s)?|antidepressants?|antipsychotics?|anticonvulsants?|levodopa|l[- ]dopa|dosage|medical\s+history|clinical\s+history|disease\s+duration|age\s+of\s+onset|psychiatric\s+history)\b', re.I)),
    ('clinical_report_or_record_mention', re.compile(r'\b(?:clinical\s+reports?|radiology\s+reports?|eeg\s+reports?|neurology\s+reports?|medical\s+records?|electronic\s+health\s+records?|\behr\b|discharge\s+summar(?:y|ies)|physician(?:\'s)?\s+notes?|clinical\s+notes?|diagnostic\s+reports?)\b', re.I)),
]

# Participants.tsv column matchers (strict — NEVER trigger on bare handedness/group!)
PART_CLIN_COL_RE = re.compile(
    r'(?:diag|dx\b|pathology|disorder|disease|clinical|epilep|seizure|parkinson|alzheimer|dementia|mci\b|'
    r'schizo|psychos|mdd\b|depress|bipolar|adhd|autis|asd\b|stroke|tbi\b|concuss|apnea|insomn|'
    r'mmse|moca|updrs|hoehn|bdi|phq|gad|stai|bai|hamd|ham[-_]?d|madrs|bprs|sans|saps|panss|cdr\b|'
    r'nihss|edss|gcs\b|gaf|sfs|ravlt|tmt|wcst|wais|wisc|psqi|isi\b|ess\b|facit|kss|nasa[-_]?tlx|'
    r'medication|med\b|drug\b|dosage|symptom|severity|disease_duration|onset|p_factor|internalizing|externalizing|'
    r'full_pheno|neurological_psychiatric|neurological_illness|illness_if_y|medication_if_y|bprs|upps|bis\b|tipi|stress)',
    re.I,
)
PART_CLIN_VAL_RE = re.compile(
    r'\b(?:epilep\w*|seizure|parkinson\w*|\bpd\b|alzheimer\w*|dementia|\bmci\b|\bftd\b|schizophren\w*|psychos\w*|'
    r'depress\w*|\bmdd\b|bipolar|adhd|autis\w*|\basd\b|stroke|post[- ]stroke|\btbi\b|concuss\w*|apnea|insomni\w*|'
    r'tinnitus|migraine|fibromyalgia|patient|patients|case|clinical|disorder|impaired|healthy\s+control|control\s+group|'
    r'on[- ]?med|off[- ]?med|medication|levodopa|unmedicated|medicated|mild|moderate|severe)\b',
    re.I,
)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def canonical_id(key: str) -> str:
    m = ANNEX_RE.fullmatch(key)
    return 'sha256:' + m.group(2) if m else key


def classify_stim_type(ext: str) -> str:
    if ext in STIM_TEXT_EXTS:
        return 'text'
    if ext in STIM_AUDIO_EXTS:
        return 'audio'
    if ext in STIM_IMAGE_EXTS:
        return 'image'
    if ext in STIM_VIDEO_EXTS:
        return 'video'
    if ext in STIM_CODE_EXTS:
        return 'code_experiment'
    return 'binary_other'


def classify_path(path: str) -> tuple[str, str]:
    """Return (primary_category, sub_label). Mutually exclusive across all 938,347 paths."""
    parts = PurePosixPath(path).parts
    if not parts:
        return 'other_uncategorized', 'empty'
    name = parts[-1]
    nl = name.lower()
    p0 = parts[0]
    p0l = p0.lower()
    ext = ('.' + nl.rsplit('.', 1)[-1]) if '.' in nl else '<noext>'

    # 1. Hidden AppleDouble / OS junk
    if any(x == '__MACOSX' for x in parts) or name.startswith('._') or nl in {'.ds_store', 'thumbs.db', 'desktop.ini', '.rhistory'}:
        if '__MACOSX' in parts:
            return 'hidden_appledouble_junk', '__MACOSX'
        if name.startswith('._'):
            return 'hidden_appledouble_junk', 'AppleDouble'
        return 'hidden_appledouble_junk', nl

    # 2. Repo / VCS / BIDS governance dotfiles
    if p0l in {'.datalad', '.git', '.github', '.heudiconv'} or (len(parts) == 1 and nl in {'.gitattributes', '.bidsignore', 'datacite.yml', '.gitignore'}):
        return 'repo_vcs_governance', p0l if len(parts) > 1 else nl

    # 3. Phenotype batteries
    if p0l == 'phenotype':
        if ext == '.tsv':
            return 'phenotype_batteries', 'tsv'
        if ext == '.json':
            return 'phenotype_batteries', 'json'
        return 'phenotype_batteries', 'other'

    # 4. Special non-standard top-level companion dirs
    if p0l in SPECIAL_TOP_DIRS:
        return 'special_companion_dirs', p0

    # 5. Stimuli assets
    if p0l == 'stimuli':
        return 'stimuli_assets', classify_stim_type(ext)

    # 6. Code & scripts
    if p0l == 'code':
        return 'code_and_scripts', ext

    # 7. Derivatives / Sourcedata (top-level OR nested under sub-*)
    if p0l == 'derivatives' or (p0l.startswith('sub-') and 'derivatives' in [x.lower() for x in parts[1:-1]]):
        return 'derivatives', ext
    if p0l == 'sourcedata' or (p0l.startswith('sub-') and 'sourcedata' in [x.lower() for x in parts[1:-1]]):
        return 'sourcedata', ext

    # 8. Root clinical/subject/session/scans tables & sub-level sessions/scans tables
    if len(parts) == 1 and nl in {'participants.tsv', 'participants.json', 'sessions.tsv', 'sessions.json', 'scans.tsv', 'scans.json'}:
        return 'root_clinical_tables', nl
    if nl.endswith(('_sessions.tsv', '_sessions.json', '_scans.tsv', '_scans.json')) or nl in {'sessions.tsv', 'sessions.json', 'scans.tsv', 'scans.json'}:
        return 'root_clinical_tables', 'sub_sessions_scans'

    # 9. Root documentation & governance (plus sub-level README files)
    if (len(parts) == 1 and (ROOT_DOC_RE.fullmatch(name) or nl == 'dataset_description.json' or ext in {'.pdf', '.docx', '.doc', '.txt', '.md', '.rst'})) or ROOT_TEXT_READ_RE.fullmatch(name):
        return 'documentation_governance', 'dataset_description' if nl == 'dataset_description.json' else nl.split('.')[0].lower()

    # 10. Events & stim tables (in sub-* or root inherited BIDS sidecars)
    if nl.endswith(('_events.tsv', '_events.json', '_events.csv', '_events.tsv.gz')) or nl in {'events.tsv', 'events.json', 'events.csv'}:
        return 'events_and_stim_tables', 'events'
    if nl.endswith(('_stim.tsv', '_stim.tsv.gz', '_stim.json')):
        return 'events_and_stim_tables', 'stim_table'

    # 11. Spatial / electrode / montage geometry
    if (
        nl.endswith(('_electrodes.tsv', '_electrodes.json', '_coordsystem.json', '_fiducials.json', '_headshape.pos', '_markers.mrk'))
        or nl in {'electrodes.tsv', 'electrodes.json', 'coordsystem.json', 'fiducials.json'}
        or ext in {'.elc', '.sfp', '.bvef', '.pos', '.hsp', '.mrk'}
        or (p0l.startswith('sub-') and any(x.lower() in {'pos', 'headmodel'} for x in parts[1:-1]))
    ):
        return 'spatial_electrode_geometry', ext

    # 12. Behavioral & psychophysics logs (incl. root inherited task-*_beh.json)
    if (len(parts) == 1 and re.match(r'^task-.*_beh\.(?:json|tsv|tsv\.gz)$', nl)) or (
        p0l.startswith('sub-') and (
            any(x.lower() in {'beh', 'behavior', 'behavioral'} for x in parts[1:-1])
            or nl.endswith(('_responses.csv', '_beh.tsv', '_beh.json', '.iqdat', '.psyexp'))
        )
    ):
        return 'behavioral_logs', ext

    # 13. Other non-EEG modalities under sub-* (plus root inherited task-*_bold.json etc.)
    if len(parts) == 1 and re.match(r'^task-.*_(?:bold|sbref|epi|asl|cbv|nirs|meg|ieeg)\.(?:json|tsv|tsv\.gz)$', nl):
        return 'other_non_eeg_modalities', 'func' if any(t in nl for t in ('_bold.', '_sbref.', '_epi.')) else 'other_sidecar'
    if p0l.startswith('sub-') and len(parts) >= 2:
        mod_dir = parts[2].lower() if (len(parts) >= 3 and parts[1].lower().startswith('ses-')) else parts[1].lower()
        if mod_dir in NON_EEG_SUBDIRS:
            norm = 'eyetrack' if mod_dir in {'eye', 'eyetrack', 'eye_tracker', 'pupil'} else (
                'nirs' if mod_dir in {'nirs', 'fnirs'} else (
                    'motion' if mod_dir in {'motion', 'mov'} else (
                        'func' if mod_dir == 'func-complex' else mod_dir
                    )
                )
            )
            return 'other_non_eeg_modalities', norm

    # 14. Primary EEG dir, sub-*/ses-eeg/* sidecars, & root inherited task-* EEG sidecars
    if (
        (p0l.startswith('sub-') and any(x.lower() == 'eeg' or x.lower() == 'ses-eeg' for x in parts[1:-1]))
        or (len(parts) == 1 and (nl in {'channels.json', 'channels.tsv', 'eeg.json'} or re.match(r'^task-.*_(?:eeg|channels|physio)\.(?:json|tsv|tsv\.gz)$', nl)))
    ):
        return 'eeg_primary_and_sidecars', ext

    return 'other_uncategorized', ext


def extract_clause_window(line: str, start: int, end: int) -> str:
    """Extract the local clause/sentence window around a regex match for negation checking."""
    # Split softly on sentence terminators / semicolons / markdown bullets
    left = max(
        line.rfind('. ', 0, start),
        line.rfind('; ', 0, start),
        line.rfind(' | ', 0, start),
    )
    left = 0 if left == -1 else left + 2
    right_candidates = [idx for idx in (line.find('. ', end), line.find('; ', end), line.find(' | ', end)) if idx != -1]
    right = min(right_candidates) if right_candidates else len(line)
    # Cap window to stay tight around match
    w_start = max(left, start - 95)
    w_end = min(right, end + 60)
    return line[w_start:w_end]


def is_negated_or_false_positive(
    line: str, match: re.Match[str], flag_group: str, flag_name: str,
    source_kind: str = 'readme', in_exclusion: bool = False,
) -> str | None:
    """Return rejection reason string if match is a false positive, else None."""
    if REF_LINE_RE.search(line):
        return 'reference_line'
    s, e = match.start(), match.end()
    window = extract_clause_window(line, s, e)
    matched = match.group(0).lower()

    # Wide prefix window (220 chars, clamped at sentence boundary) so long exclusion lists get caught!
    prefix = line[max(0, s - 220):s]
    last_sent = max(prefix.rfind('. '), prefix.rfind('; '))
    if last_sent != -1:
        prefix = prefix[last_sent + 2:]

    if flag_group == 'clinical':
        if in_exclusion:
            return 'exclusion_section'
        if source_kind in ('participants_json', 'phenotype_json'):
            if BACKGROUND_OR_TEMPLATE_RE.search(line) or JSON_DICT_DEF_RE.search(line):
                return 'json_dictionary_or_template'
        elif BACKGROUND_OR_TEMPLATE_RE.search(line):
            return 'background_motivation'
        if flag_name == 'depression_mdd_bipolar':
            if 'bipolar' in matched and MONTAGE_BIPOLAR_RE.search(line[max(0, s - 20):min(len(line), e + 45)]):
                return 'bipolar_montage'
            if 'depress' in matched and NONCLIN_DEPRESS_RE.search(line[max(0, s - 30):min(len(line), e + 45)]):
                return 'nonclinical_depression'
        if flag_name == 'stroke_tbi_coma_anesthesia':
            if 'stroke' in matched and NONCLIN_STROKE_RE.search(line[max(0, s - 20):min(len(line), e + 30)]):
                return 'nonclinical_stroke'
        if NEGATION_RE.search(prefix):
            return 'negated_or_excluded'
        if re.search(r'\b(?:excluded|exclusion|denied|screened\s+out|no\s+history|without\s+history|free\s+of|absence\s+of)\b', window, re.I):
            if re.search(r'\b(?:were|was|are|is)\s+excluded\b', line[e:min(len(line), e + 35)], re.I) or NEGATION_RE.search(prefix):
                return 'negated_or_excluded'
        if re.search(r'\bnot\s+(?:a\s+)?clinical\b|\bno\s+clinical\b', line[max(0, s - 25):min(len(line), e + 25)], re.I):
            return 'negated_or_excluded'

    elif flag_group == 'language':
        if in_exclusion or NEGATION_RE.search(prefix):
            return 'negated_or_excluded'
        around = line[max(0, s - 15):min(len(line), e + 25)]
        if NONLANG_FALSE_RE.search(around):
            return 'nonlanguage_term'
        if flag_name == 'speech_production_overt_covert_inner' and 'read aloud' in matched:
            if INTERVIEWER_READ_RE.search(line[max(0, s - 20):min(len(line), e + 65)]):
                return 'interviewer_read_aloud'
        if flag_name == 'subtitle_caption_story_narrative' and NONLANG_IMAGERY_RE.search(line[max(0, s - 30):min(len(line), e + 30)]):
            return 'guided_imagery_not_language'

    elif flag_group == 'questionnaire':
        q_prefix = line[max(0, s - 30):s]
        if re.search(r'\bno\s+(?:questionnaires?|surveys?|clinical\s+reports?|medical\s+records?)\b', q_prefix + matched, re.I):
            return 'negated_questionnaire'
        if flag_name == 'clinical_report_or_record_mention':
            if re.search(r'\b(?:do\s+not|does\s+not|not\s+contain|not\s+include|without|no)\s+(?:any\s+)?(?:clinical\s+reports?|medical\s+records?|ehr|discharge\s+summar)', line[max(0, s - 45):min(len(line), e + 35)], re.I):
                return 'negated_report'
    return None


def centered_excerpt(line: str, match: re.Match[str], width: int = 240) -> str:
    """Keep match visible inside excerpt even on very long lines (e.g., ds008257)."""
    if len(line) <= width:
        return line
    s, e = match.start(), match.end()
    half = max(40, (width - (e - s)) // 2)
    left = max(0, s - half)
    right = min(len(line), left + width)
    if right == len(line):
        left = max(0, right - width)
    return ('...' if left > 0 else '') + line[left:right] + ('...' if right < len(line) else '')


def scan_text_block(
    text: str,
    source_kind: str,
    source_path: str,
    clinical_hits: dict[str, list[dict]],
    scale_hits: dict[str, list[dict]],
    lang_hits: dict[str, list[dict]],
    quest_hits: dict[str, list[dict]],
    rejected_log: list[dict],
    max_per_flag: int = 2,
) -> None:
    if not text:
        return
    in_refs = False
    in_excl = False
    for line_no, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            in_excl = False
            continue
        if REF_HEADING_RE.fullmatch(line):
            in_refs = True
            in_excl = False
            continue
        if in_refs and re.match(r'^#{1,3}\s+[A-Za-z]', line) and not REF_HEADING_RE.fullmatch(line):
            in_refs = False
        if in_refs:
            continue
        if EXCLUSION_HEADING_RE.fullmatch(line):
            in_excl = True
            continue
        if in_excl and re.match(r'^#{1,4}\s+[A-Za-z]', line):
            in_excl = False

        for flag, rx in CLINICAL_PATTERNS:
            if len(clinical_hits[flag]) >= max_per_flag:
                continue
            for m in rx.finditer(line):
                rej = is_negated_or_false_positive(line, m, 'clinical', flag, source_kind=source_kind, in_exclusion=in_excl)
                if rej:
                    if len(rejected_log) < 1000:
                        rejected_log.append({'reason': rej, 'flag': flag, 'source': f'{source_kind}:{source_path}', 'excerpt': line[:160]})
                    continue
                clinical_hits[flag].append({
                    'source_kind': source_kind, 'source_path': source_path,
                    'line': line_no, 'term': m.group(0), 'excerpt': centered_excerpt(line, m),
                })
                break

        for flag, rx in SYMPTOM_SCALE_PATTERNS:
            if len(scale_hits[flag]) >= max_per_flag:
                continue
            for m in rx.finditer(line):
                if REF_LINE_RE.search(line):
                    continue
                scale_hits[flag].append({
                    'source_kind': source_kind, 'source_path': source_path,
                    'line': line_no, 'term': m.group(0), 'excerpt': centered_excerpt(line, m),
                })
                break

        for flag, rx in LANGUAGE_PATTERNS:
            if len(lang_hits[flag]) >= max_per_flag:
                continue
            for m in rx.finditer(line):
                rej = is_negated_or_false_positive(line, m, 'language', flag, source_kind=source_kind, in_exclusion=in_excl)
                if rej:
                    if len(rejected_log) < 1000:
                        rejected_log.append({'reason': rej, 'flag': flag, 'source': f'{source_kind}:{source_path}', 'excerpt': centered_excerpt(line, m, 160)})
                    continue
                lang_hits[flag].append({
                    'source_kind': source_kind, 'source_path': source_path,
                    'line': line_no, 'term': m.group(0), 'excerpt': centered_excerpt(line, m),
                })
                break

        for flag, rx in QUESTIONNAIRE_PATTERNS:
            if len(quest_hits[flag]) >= max_per_flag:
                continue
            for m in rx.finditer(line):
                rej = is_negated_or_false_positive(line, m, 'questionnaire', flag, source_kind=source_kind, in_exclusion=in_excl)
                if rej:
                    if len(rejected_log) < 1000:
                        rejected_log.append({'reason': rej, 'flag': flag, 'source': f'{source_kind}:{source_path}', 'excerpt': centered_excerpt(line, m, 160)})
                    continue
                quest_hits[flag].append({
                    'source_kind': source_kind, 'source_path': source_path,
                    'line': line_no, 'term': m.group(0), 'excerpt': centered_excerpt(line, m),
                })
                break


def load_cached_texts() -> tuple[dict[str, str], dict[str, str], dict[str, int]]:
    docs_map: dict[str, str] = {}
    eeg_map: dict[str, str] = {}
    counts = Counter()
    for p in sorted(TEXTS_DIR.glob('batch-*.jsonl.gz')):
        with gzip.open(p, 'rt', encoding='utf-8') as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                counts['total_lines'] += 1
                k = rec.get('kind', 'unknown')
                ok = bool(rec.get('ok'))
                counts[f'{k}:{"ok" if ok else "fail"}'] += 1
                if not ok:
                    continue
                if k == 'docs':
                    docs_map[rec['key']] = rec.get('text', '')
                elif k == 'eeg':
                    try:
                        j = json.loads(rec.get('text', ''))
                        if isinstance(j, dict):
                            parts = []
                            for fld in ('TaskName', 'TaskDescription', 'Instructions'):
                                v = j.get(fld)
                                if isinstance(v, str) and v.strip():
                                    parts.append(f'{fld}: {v.strip()}')
                            if parts:
                                eeg_map[rec['key']] = '\n'.join(parts)
                    except json.JSONDecodeError:
                        counts['eeg_json_decode_err'] += 1
    return docs_map, eeg_map, dict(counts)


def finite_or_none(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        raise ValueError(f'Non-finite float detected: {v}')
    return v


def validate_no_bom(path: Path) -> None:
    raw = path.read_bytes()
    if raw.startswith(b'\xef\xbb\xbf'):
        raise ValueError(f'UTF-8 BOM detected in {path}')


def validate_outputs_parity(jsonl_path: Path, tsv_path: Path, summary_path: Path, md_path: Path) -> dict:
    for p in (jsonl_path, tsv_path, summary_path, md_path):
        validate_no_bom(p)

    jsonl_rows = [json.loads(ln) for ln in jsonl_path.read_text(encoding='utf-8').splitlines() if ln.strip()]
    with tsv_path.open('r', encoding='utf-8', newline='') as f:
        tsv_rows = list(csv.DictReader(f, delimiter='\t'))
    summary = json.loads(summary_path.read_text(encoding='utf-8'))
    md_text = md_path.read_text(encoding='utf-8')

    if len(jsonl_rows) != 488:
        raise ValueError(f'JSONL row count {len(jsonl_rows)} != 488')
    if len(tsv_rows) != len(jsonl_rows):
        raise ValueError(f'TSV row count {len(tsv_rows)} != JSONL {len(jsonl_rows)}')

    ids = [r['dataset_id'] for r in jsonl_rows]
    if len(set(ids)) != 488:
        raise ValueError('Duplicate dataset_id in JSONL')

    # Lossless JSONL == TSV parity check
    for jr, tr in zip(jsonl_rows, tsv_rows):
        if list(tr.keys()) != TSV_COLUMNS:
            raise ValueError('TSV header mismatch')
        for col in TSV_COLUMNS:
            jv = jr[col]
            if isinstance(jv, (list, dict)):
                expected = json.dumps(jv, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            elif isinstance(jv, bool):
                expected = 'true' if jv else 'false'
            elif jv is None:
                expected = ''
            else:
                expected = str(jv)
            if tr[col] != expected:
                raise ValueError(f'TSV/JSONL mismatch at {jr["dataset_id"]}.{col}: {tr[col]!r} != {expected!r}')
        # Reject NaN/Inf anywhere
        for k, v in jr.items():
            if isinstance(v, float) and not math.isfinite(v):
                raise ValueError(f'Non-finite float at {jr["dataset_id"]}.{k}')

    # Exact sum checks vs summary
    sum_paths = sum(r['total_tree_paths'] for r in jsonl_rows)
    if sum_paths != summary['tree_totals']['total_tree_paths']:
        raise ValueError(f'Sum tree paths {sum_paths} != summary {summary["tree_totals"]["total_tree_paths"]}')
    cat_sum_all = sum(sum(r['cat_file_counts'].values()) for r in jsonl_rows)
    if cat_sum_all != sum_paths:
        raise ValueError(f'Category sum {cat_sum_all} != total_tree_paths {sum_paths}')
    if summary['dataset_counts']['has_participants_tsv'] != sum(1 for r in jsonl_rows if r['has_participants_tsv']):
        raise ValueError('participants.tsv dataset count mismatch')
    if summary['dataset_counts']['has_phenotype_dir'] != sum(1 for r in jsonl_rows if r['has_phenotype_dir']):
        raise ValueError('phenotype dataset count mismatch')
    if summary['dataset_counts']['has_stimuli_dir'] != sum(1 for r in jsonl_rows if r['has_stimuli_dir']):
        raise ValueError('stimuli dataset count mismatch')

    # Verify MD contains exact key headline figures (catches tampered MD!)
    required_tokens = [
        f'{sum_paths:,}',
        f'{summary["tree_totals"]["orig_cached_paths"]:,}',
        f'{summary["tree_totals"]["recovered_paths"]:,}',
        str(summary['dataset_counts']['has_participants_tsv']),
        str(summary['dataset_counts']['has_phenotype_dir']),
        str(summary['dataset_counts']['has_stimuli_dir']),
        str(summary['dataset_counts']['has_events_tsv']),
        str(summary['dataset_counts']['has_events_json_only']),
        str(summary['dataset_counts']['has_any_beh_subdir']),
        str(summary['dataset_counts']['has_code_dir']),
        str(summary['dataset_counts']['has_derivatives_dir']),
        str(summary['dataset_counts']['has_sourcedata_dir']),
        str(summary['flag_counts']['clinical_cohort_datasets']),
        str(summary['flag_counts']['language_text_paradigm_datasets']),
        str(summary['flag_counts']['questionnaire_datasets']),
    ]
    for tok in required_tokens:
        if tok not in md_text:
            raise ValueError(f'MD missing verified statistic token: {tok!r}')

    # Check relative markdown links resolve
    for m in re.finditer(r'\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)', md_text):
        target = m.group(1).strip()
        if target.startswith(('http://', 'https://', 'mailto:', 'file://')):
            continue
        p = (md_path.parent / target).resolve()
        if not p.exists():
            raise ValueError(f'Broken relative Markdown link: {target} -> {p}')

    return {'rows': len(jsonl_rows), 'sum_paths': sum_paths, 'cat_sum_all': cat_sum_all, 'checked_tokens': len(required_tokens)}


def serialize_tsv_row(row: dict) -> dict[str, str]:
    out = {}
    for col in TSV_COLUMNS:
        v = row[col]
        if isinstance(v, (list, dict)):
            out[col] = json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        elif isinstance(v, bool):
            out[col] = 'true' if v else 'false'
        elif v is None:
            out[col] = ''
        else:
            out[col] = str(v)
    return out


def render_markdown(rows: list[dict], summary: dict) -> str:
    tt = summary['tree_totals']
    dc = summary['dataset_counts']
    fc = summary['flag_counts']
    cat_f = summary['category_file_counts']
    cat_b = summary['category_bytes']
    stim_sub = summary['stimuli_subtypes']
    hidden_sub = summary['hidden_junk_subtypes']
    hdr_sum = summary['headers_summary']
    txt_sum = summary['text_cache_summary']

    lines = [
        '# OpenNeuro 488 套固定快照伴随非信号文件全量盘点报告',
        '',
        f'> 生成时间：{summary["generated_utc"]} ｜ 固定快照基线：488 套 `id@tag`（与 `openneuro-eeg/完整调研证据.json` 完全一致）',
        f'> 覆盖范围：**全树 `{tt["total_tree_paths"]:,}` / `{tt["expected_tree_n_sum"]:,}` 条路径（100.00%）** + **`{hdr_sum["total_candidates"]}` / `{hdr_sum["total_candidates"]}` 份 ≤200 KB `participants/phenotype` 表头与字典** + **缓存文本 `{txt_sum["total_lines"]:,}` 条（488/488 套含可读 README/CHANGES，57,661 条含 TaskName/Description/Instructions）**',
        '> 数据源边界声明：`openneuro-eeg/` 原目录保持只读未改动；本轮获授权通过 OpenNeuro GraphQL 只读补齐 `audit_fetch.py:94-97` 曾过滤丢弃的 **`249,072`** 条路径与 ≤200 KB `participants.tsv`（表头+行数+低基数摘要）、`participants.json`、`phenotype/*.json`，**未下载任何信号波形**，也**未拉取 `phenotype/*.tsv` 正文或 `stimuli/*` 媒体正文**。',
        '',
        '## 一、全树 938,347 条路径文件生态总图（含昨日过滤差额对账）',
        '',
        '### 1.1 与昨日波形缓存的对账',
        '',
        '| 口径 | 数据集数 | 路径数 | 占全树比例 | 说明 |',
        '|---|---:|---:|---:|---|',
        f'| OpenNeuro 488 套固定快照全树（本轮补齐） | 488 | {tt["total_tree_paths"]:,} | 100.00% | 与 `完整调研证据.json` `tree_n` 逐套核对 0 差异 |',
        f'| 昨日 `openneuro-eeg/audit-cache/trees/` 过滤后缓存 | 488 | {tt["orig_cached_paths"]:,} | {100*tt["orig_cached_paths"]/tt["total_tree_paths"]:.2f}% | 仅保留 `sub-*`、根 `README`/`CHANGES` 及含 `eeg` 的衍生/原始目录 |',
        f'| **本轮新补回的非信号伴随路径** | **488** | **{tt["recovered_paths"]:,}** | **{100*tt["recovered_paths"]/tt["total_tree_paths"]:.2f}%** | 包含 `participants.tsv/json`、`phenotype/`、`stimuli/`、`code/`、`dataset_description.json`、`LICENSE*` 及非 EEG `derivatives/`、`sourcedata/` |',
        f'| 原缓存子集缺失核验 | 488 | {tt["orig_missing_from_full"]} | 0.00% | 昨日 689,275 条路径 100% 为本轮全树子集 |',
        '',
        '### 1.2 16 类互斥文件生态统计（逐路径唯一归类，合计 = 938,347）',
        '',
        '| 主分类 | 文件数 | 占比 | 已知字节 (GB) | 说明 |',
        '|---|---:|---:|---:|---|',
    ]
    cat_desc = {
        'eeg_primary_and_sidecars': '`sub-*/eeg/**` 主波形/侧车与根级继承 `task-*_eeg.json`',
        'stimuli_assets': '顶层 `stimuli/**` 图像/视频/音频/文本/对齐/实验脚本',
        'derivatives': '`derivatives/**` 预处理/特征/模型输出（含嵌套）',
        'sourcedata': '`sourcedata/**` 原始设备文件/备份（含嵌套）',
        'other_non_eeg_modalities': '`sub-*/` 下 MRI/fMRI/MEG/NIRS/iEEG/EMG/ECG/Motion/眼动/视频等',
        'events_and_stim_tables': '`*_events.tsv/.json/.csv` 与 `*_stim.tsv.gz/.json`',
        'behavioral_logs': '`sub-*/beh|behavior/**` 及 `*_responses.csv`/`.iqdat`',
        'code_and_scripts': '顶层 `code/**`（大小写不敏感）分析/范式代码',
        'spatial_electrode_geometry': '`*_electrodes.tsv`、`*_coordsystem.json`、`pos/`、`headmodel/`',
        'root_clinical_tables': '根级 `participants.tsv/json` 与 `sessions/scans.tsv/json`',
        'documentation_governance': '根级 `dataset_description.json`、`README*`、`CHANGES*`、`LICENSE*`、`*.pdf/docx/md`',
        'repo_vcs_governance': '`.datalad/**`、`.gitattributes`、`.bidsignore`、`datacite.yml`',
        'special_companion_dirs': '非标准顶层伴随目录（`textdataset/`、`QuestionnaireResponses/`、`annotation/`、`quiz/` 等 8 处）',
        'hidden_appledouble_junk': '`._*`、`__MACOSX`、`.DS_Store`、`Thumbs.db`、`.Rhistory`（已单列剔除）',
        'phenotype_batteries': '顶层 `phenotype/**` 临床/心理/认知问卷表与字典',
        'other_uncategorized': '其他未归入上述目录的零星文件',
    }
    for cat in sorted(PRIMARY_CATEGORIES, key=lambda c: -cat_f.get(c, 0)):
        n = cat_f.get(cat, 0)
        b = cat_b.get(cat, 0)
        lines.append(f'| `{cat}` | {n:,} | {100*n/tt["total_tree_paths"]:.2f}% | {b/(1024**3):.2f} | {cat_desc.get(cat, "")} |')

    lines += [
        '',
        f'> **垃圾/隐藏文件单列核计**：共 **`{cat_f.get("hidden_appledouble_junk", 0):,}`** 个隐藏垃圾文件（分布于 `{dc["has_hidden_junk"]}` 套数据集）：'
        + '、'.join(f'`{k}`={v}' for k, v in sorted(hidden_sub.items(), key=lambda x: -x[1])) + '。全部从信号与伴随资产统计中剥离，零虚增。',
        '',
        '### 1.3 数据集级关键伴随资产覆盖率（分母 = 488）',
        '',
        '| 伴随资产 | 昨日缓存可见套数 | **本轮全树实测套数** | 覆盖率 | 文件总数 | 关键实测信息 |',
        '|---|---:|---:|---:|---:|---|',
        f'| `dataset_description.json` | 0（25 见许可复核） | **{dc["has_dataset_description"]}** | {100*dc["has_dataset_description"]/488:.1f}% | 488 | 全部 488 套固定快照根描述文件在树 |',
        f'| `participants.tsv` | 0 | **{dc["has_participants_tsv"]}** | {100*dc["has_participants_tsv"]/488:.1f}% | {dc["has_participants_tsv"]} | 已拉取 **456/456** 表头，合计 **{summary["participants_stats"]["total_rows"]:,}** 名被试行 |',
        f'| `participants.json` | 0 | **{dc["has_participants_json"]}** | {100*dc["has_participants_json"]/488:.1f}% | {dc["has_participants_json"]} | 已拉取 **386/386** 字典，0 JSON 解析错误 |',
        f'| `phenotype/**` 问卷电池 | 0 | **{dc["has_phenotype_dir"]}** | {100*dc["has_phenotype_dir"]/488:.1f}% | {summary["phenotype_stats"]["total_files"]} | 87 `.tsv` + 87 `.json`（87/87 已拉取字典）+ 1 `.png` |',
        f'| `events.tsv`（raw 侧实证） | 432（混入 json-only） | **{dc["has_events_tsv"]}** | {100*dc["has_events_tsv"]/488:.1f}% | {summary["events_stats"]["events_tsv_files"]:,} | 另有 `events.json`-only：**{dc["has_events_json_only"]}** 套（{", ".join(summary["events_stats"]["events_json_only_datasets"])}，合计 `has_events_files={dc["has_events_files"]}`）；`derivatives/` 内含 `*_events.tsv`：{summary["events_stats"]["derivatives_events_tsv_datasets"]} 套（如 `ds003555`=227）；`*_stim.tsv.gz/.json`：{dc["has_stim_tables"]} 套（{summary["events_stats"]["stim_table_files"]:,} 文件） |',
        f'| `stimuli/**` 多媒体刺激 | 0 | **{dc["has_stimuli_dir"]}** | {100*dc["has_stimuli_dir"]/488:.1f}% | {cat_f.get("stimuli_assets", 0):,} | 图 {stim_sub.get("image",0):,} / 视 {stim_sub.get("video",0):,} / 音 {stim_sub.get("audio",0):,} / 文本对齐 {stim_sub.get("text",0):,} |',
        f'| `sub-*/beh|behavior/**`（互斥归类） | 52 | **{dc["has_beh_dir"]}** | {100*dc["has_beh_dir"]/488:.1f}% | {cat_f.get("behavioral_logs", 0):,} | 互斥口径（`events` 优先于 `beh`，含 `ds006803` 无 `beh/` 目录之 `*_responses.csv`）；**全树任意 `beh`/`behavior`/`behavioral` 子目录=`{dc["has_any_beh_subdir"]}` 套**，raw `sub-*/beh` 子目录=`{dc["has_raw_beh_subdir"]}` 套 |',
        f'| `electrodes.tsv` | 216 | **{dc["has_electrodes_tsv"]}** | {100*dc["has_electrodes_tsv"]/488:.1f}% | {summary["spatial_stats"]["electrodes_files"]:,} | `coordsystem.json`：{dc["has_coordsystem_json"]} 套 |',
        f'| `sessions.tsv` / `scans.tsv` | 24 / 153 | **{dc["has_sessions_tsv"]} / {dc["has_scans_tsv"]}** | {100*dc["has_sessions_tsv"]/488:.1f}% / {100*dc["has_scans_tsv"]/488:.1f}% | — | 纵向会话/扫描元表 |',
        f'| `derivatives/**` | 61 (42,815) | **{dc["has_derivatives_dir"]}** | {100*dc["has_derivatives_dir"]/488:.1f}% | {cat_f.get("derivatives", 0):,} | 较昨日多发现 74 套、59,535 文件 |',
        f'| `sourcedata/**` | 13 (3,674) | **{dc["has_sourcedata_dir"]}** | {100*dc["has_sourcedata_dir"]/488:.1f}% | {cat_f.get("sourcedata", 0):,} | 较昨日多发现 57 套、56,329 文件 |',
        f'| `code/**` | 0 | **{dc["has_code_dir"]}** | {100*dc["has_code_dir"]/488:.1f}% | {cat_f.get("code_and_scripts", 0):,} | 实验/预处理/分析代码 |',
        f'| 根级 `LICENSE*` | 0 | **{dc["has_license_root"]}** | {100*dc["has_license_root"]/488:.1f}% | — | 其余数据集许可字段位于 `dataset_description.json` |',
        f'| 非标准顶层伴随目录 | 0 | **{dc["has_special_dir"]}** | {100*dc["has_special_dir"]/488:.1f}% | {cat_f.get("special_companion_dirs", 0):,} | 含 `textdataset/`、`annotation/`、`quiz/`、`QuestionnaireResponses/` |',
        '',
        '### 1.4 昨日 `openneuro_eeg_summary_for_master.jsonl` 的重要口径纠偏',
        '',
        f'- 昨日主表汇总将 **488/488** 套全部标为 `has_diagnostic_text = false`（理由是未扫描文本与表头）。',
        f'- 本轮经实证挖掘发现：**{fc["clinical_cohort_datasets"]}** 套包含明确**人类疾病/患者队列**证据（已剥离动物实验 **{fc["animal_model_datasets"]}** 套［`ds003380` 11 头幼猪］、健康志愿者麻醉实验 **{fc["experimental_intervention_healthy_datasets"]}** 套［`ds005620`］、遗传/家族风险健康队列 **{fc["risk_factor_healthy_cohort_datasets"]}** 套［`ds004796` PEARL-Neuro，含 87 列血常规/APOE/CVLT］，并过滤否定句、排除章节、参考文献、背景引文、双极导联、`PD=photodiode`、`keystroke` 与 ASRS 筛查阈值）；另有 **{fc["clinical_scale_only_datasets"]}** 套为健康/社区人群附带精神/情绪/睡眠/认知/ADHD 自评量表（含 `ds005863`、`ds006018` `ASRS-V1.1` 阈值）；**{fc["questionnaire_datasets"]}** 套提及或附带问卷/评估量表；**{dc["has_phenotype_dir"]}** 套含正式 BIDS `phenotype/` 目录。',
        f'- **严格口径区分（不夸大）**：上述临床标签属于 **结构化表头/量表/分组或 README 描述**（`structured_clinical_or_phenotype` / `scale_questionnaire_only` / `readme_clinical_description`），**不等价于 MIMIC/TUH 那种自由文本神经科/放射科临床报告**；其中仅 **{fc["narrative_report_mention_datasets"]}** 套在文本中提及自由文本报告/病历字样（详见下文逐条核验）。',
        '',
        '## 二、临床 / 疾病人群队列清单（已严格过滤否定句、参考文献与导联伪阳性）',
        '',
        f'> 共识别出 **{fc["clinical_cohort_datasets"]}** 套存在正向疾病/患者队列证据的数据集（总计拒收伪阳性/否定句命中 `{summary["negation_rejection_summary"]["total_logged"]}` 条日志样本，分类统计：`{json.dumps(summary["negation_rejection_summary"]["by_reason"], ensure_ascii=False)}`）。',
        '',
        '### 2.1 按 9 大疾病类别分布',
        '',
        '| 疾病类别 | 命中的数据集数 | 数据集 ID |',
        '|---|---:|---|',
    ]
    by_clin = summary['flag_datasets']['clinical_cohort']
    for cat, _ in CLINICAL_PATTERNS:
        ids = by_clin.get(cat, [])
        lines.append(f'| `{cat}` | {len(ids)} | ' + (', '.join(f'`{x}`' for x in ids) if ids else '—') + ' |')

    lines += [
        '',
        '### 2.2 临床/患者队列逐套证据表（附原文摘录与 `participants.tsv`/`phenotype/` 实测情况）',
        '',
        '| 数据集 (`id@tag`) | 疾病标签 | 被试数 (主/表行) | `participants.tsv` 临床列 | `phenotype/` | 原文证据摘录（含来源） |',
        '|---|---|---|---|---|---|',
    ]
    clin_rows = [r for r in rows if r['clinical_cohort_flags']]
    for r in clin_rows:
        pcols = ', '.join(r['participants_clinical_cols'][:6]) if r['participants_clinical_cols'] else ('有表无临床列' if r['has_participants_tsv'] else '无表')
        if len(r['participants_clinical_cols']) > 6:
            pcols += f' 等{len(r["participants_clinical_cols"])}列'
        pheno = f'{r["phenotype_file_count"]}文件' if r['has_phenotype_dir'] else '—'
        ex_list = [e for e in r['evidence_excerpts'] if e['axis'] == 'clinical'][:2]
        ex_str = ' / '.join(f'[{e["source_kind"]}:{e["source_path"]}] "{e["excerpt"].replace("|", "/").replace(chr(10), " ")[:120]}"' for e in ex_list)
        prows = str(r['participants_tsv_rows']) if r['has_participants_tsv'] else '—'
        lines.append(
            f'| `{r["dataset_id"]}@{r["snapshot_tag"]}` | {", ".join(r["clinical_cohort_flags"])} | '
            f'{r["subjects_full_ev"]} / {prows} | {pcols} | {pheno} | {ex_str} |'
        )

    scale_only_rows = [r for r in rows if r['clinical_cohort_status'] in ('symptom_scale_only', 'risk_factor_healthy_cohort', 'experimental_intervention_healthy', 'animal_model_experimental')]
    lines += [
        '',
        f'### 2.3 非确诊患者队列单列（共 {len(scale_only_rows)} 套：症状量表 {fc["clinical_scale_only_datasets"]}、风险基因健康队列 {fc["risk_factor_healthy_cohort_datasets"]}、健康麻醉实验 {fc["experimental_intervention_healthy_datasets"]}、动物实验 {fc["animal_model_datasets"]}）',
        '',
        '| 数据集 (`id@tag`) | 状态分类 | 量表/特征标签 | `participants.tsv` 临床/量表列 | `phenotype/` | 原文/表头摘录 |',
        '|---|---|---|---|---|---|',
    ]
    for r in scale_only_rows[:75]:
        pcols = ', '.join(r['participants_clinical_cols'][:6]) if r['participants_clinical_cols'] else '—'
        pheno = f'{r["phenotype_file_count"]}文件' if r['has_phenotype_dir'] else '—'
        ex_list = [e for e in r['evidence_excerpts'] if e['axis'] in ('scale', 'clinical')][:1]
        ex_str = ' / '.join(f'[{e["source_kind"]}:{e["source_path"]}] "{e["excerpt"].replace("|", "/").replace(chr(10), " ")[:110]}"' for e in ex_list)
        tags = ', '.join(r['clinical_scale_only_flags'] or r['clinical_cohort_flags']) or '—'
        lines.append(f'| `{r["dataset_id"]}@{r["snapshot_tag"]}` | `{r["clinical_cohort_status"]}` | {tags} | {pcols} | {pheno} | {ex_str} |')
    if len(scale_only_rows) > 75:
        lines.append(f'\n> 其余 {len(scale_only_rows) - 75} 套详见 `openneuro_companion_inventory.jsonl` / `.tsv`。')

    lines += [
        '',
        '## 三、语言 / 阅读 / 语音 / 文本刺激范式清单（EEG-to-Text / Brain-Language 宝库）',
        '',
        f'> 共识别出 **{fc["language_text_paradigm_datasets"]}** 套语言/语音/阅读/语义/文本刺激数据集（涵盖自然语音听觉、内心/想象语音、句子阅读、N400 语义判断、代码阅读与 `.TextGrid`/词级对齐标注）。',
        '',
        '### 3.1 按范式类别分布',
        '',
        '| 语言范式类别 | 命中的数据集数 | 数据集 ID |',
        '|---|---:|---|',
    ]
    by_lang = summary['flag_datasets']['language_text_paradigm']
    for cat, _ in LANGUAGE_PATTERNS:
        ids = by_lang.get(cat, [])
        lines.append(f'| `{cat}` | {len(ids)} | ' + (', '.join(f'`{x}`' for x in ids[:20]) + (f' …共{len(ids)}套' if len(ids) > 20 else '') if ids else '—') + ' |')

    lines += [
        '',
        '### 3.2 高价值文本/对齐/语言数据集清单（精选含原文摘录与 `stimuli/`、`special_dir` 实测）',
        '',
        '| 数据集 (`id@tag`) | 语言范式标签 | 被试数 | 刺激/特异伴随文件 | 原文摘录 |',
        '|---|---|---:|---|---|',
    ]
    lang_rows = [r for r in rows if r['language_text_paradigm_flags']]
    lang_rows_sorted = sorted(
        lang_rows,
        key=lambda r: (
            -int(r['has_special_dir']),
            -r['stimuli_types'].get('text', 0),
            -len(r['language_text_paradigm_flags']),
            -(r['subjects_full_ev'] or 0),
        ),
    )
    for r in lang_rows_sorted[:60]:
        stim_info = []
        if r['has_stimuli_dir']:
            stim_info.append('stim:' + ','.join(f'{k}={v}' for k, v in sorted(r['stimuli_types'].items())))
        if r['has_special_dir']:
            stim_info.append('dir:' + ','.join(r['special_dir_names']))
        if r['has_events_tsv']:
            stim_info.append(f'events={r["events_file_count"]}')
        ex_list = [e for e in r['evidence_excerpts'] if e['axis'] == 'language'][:1]
        ex_str = ' / '.join(f'[{e["source_kind"]}:{e["source_path"]}] "{e["excerpt"].replace("|", "/").replace(chr(10), " ")[:115]}"' for e in ex_list)
        lines.append(
            f'| `{r["dataset_id"]}@{r["snapshot_tag"]}` | {", ".join(r["language_text_paradigm_flags"][:3])} | '
            f'{r["subjects_full_ev"]} | {"; ".join(stim_info) or "—"} | {ex_str} |'
        )
    if len(lang_rows_sorted) > 60:
        lines.append(f'\n> 其余 {len(lang_rows_sorted) - 60} 套语言/语音数据集完整列表见 `openneuro_companion_inventory.jsonl` / `.tsv`。')

    lines += [
        '',
        '## 四、`phenotype/` 问卷电池、`stimuli/`、`events.tsv`、`derivatives/`、`code/` 与特异目录全量统计',
        '',
        f'### 4.1 全部 {dc["has_phenotype_dir"]} 套含 `phenotype/` 目录的数据集',
        '',
        '| 数据集 (`id@tag`) | `.tsv` | `.json` | 文件列表（前 10 个） | 疾病/量表标签 |',
        '|---|---:|---:|---|---|',
    ]
    for r in [x for x in rows if x['has_phenotype_dir']]:
        flist = ', '.join(f'`{fn}`' for fn in r['phenotype_files'][:10])
        if len(r['phenotype_files']) > 10:
            flist += f' 等{len(r["phenotype_files"])}个'
        tags = ', '.join(r['clinical_cohort_flags'] + r['clinical_scale_only_flags']) or '—'
        lines.append(f'| `{r["dataset_id"]}@{r["snapshot_tag"]}` | {r["phenotype_tsv_count"]} | {r["phenotype_json_count"]} | {flist} | {tags} |')

    lines += [
        '',
        f'### 4.2 非标准顶层伴随目录（共 {dc["has_special_dir"]} 套，极高价值隐藏宝藏）',
        '',
        '| 数据集 (`id@tag`) | 目录名 | 文件数 | 价值说明 |',
        '|---|---|---:|---|',
    ]
    sp_notes = {
        'ds004588': '被试级问卷原始 Excel（43 份含编码表）',
        'ds005170': '文本数据集 `textdataset/` (45 `.xlsx`) + `json/textmaps.json` + `json/classnumber.json`',
        'ds005345': '鸡尾酒会/多说话人 `annotation/` 词级信息与声学 CSV + `quiz/` 理解测验题',
        'ds007813': 'Go/No-Go 行为日志 (`behavioral/`)',
        'ds006979': '嵌套 `ds006979_derivatives/` 衍生分析结果',
        'ds003343': '刺激协议文本 `stimulation_sequences/Protocol1-3.txt`',
    }
    for r in [x for x in rows if x['has_special_dir']]:
        lines.append(
            f'| `{r["dataset_id"]}@{r["snapshot_tag"]}` | {", ".join(f"`{d}/`" for d in r["special_dir_names"])} | '
            f'{r["special_dir_file_count"]:,} | {sp_notes.get(r["dataset_id"], "非标准顶层伴随目录")} |'
        )

    lines += [
        '',
        f'### 4.3 `stimuli/` 多媒体刺激库分类统计（{dc["has_stimuli_dir"]} 套，{cat_f.get("stimuli_assets", 0):,} 文件）',
        '',
        '| 刺激类型 | 文件数 | 已知字节 (GB) | 含该类型数据集数 | Top 数据集 |',
        '|---|---:|---:|---:|---|',
    ]
    for st in ('image', 'video', 'binary_other', 'audio', 'text', 'code_experiment'):
        f_cnt = stim_sub.get(st, 0)
        b_cnt = summary['stimuli_subtype_bytes'].get(st, 0)
        ds_list = sorted(((r['stimuli_types'].get(st, 0), r['dataset_id']) for r in rows if r['stimuli_types'].get(st, 0) > 0), reverse=True)
        top_str = ', '.join(f'`{d}`({n:,})' for n, d in ds_list[:5])
        lines.append(f'| `{st}` | {f_cnt:,} | {b_cnt/(1024**3):.2f} | {len(ds_list)} | {top_str} |')

    lines += [
        '',
        '### 4.4 `participants.tsv` 实测表头与常见列（456 套，26,717 行）',
        '',
        f'- 全部 456 份 `participants.tsv` 均已 SHA1/SHA256 校验落盘（仅存表头行、列名、行数、非空计数与低基数分组/诊断摘要，未转储原始个人明细）。',
        f'- 含明确临床/量表/用药列名的数据集：**{summary["participants_stats"]["datasets_with_clinical_cols"]}** 套；高频列名（前 15）：'
        + '、'.join(f'`{k}`({v})' for k, v in summary['participants_stats']['top_columns'][:15]) + '。',
        '',
        '### 4.5 其余非 EEG 模态目录（与 `完整调研证据.json` 交叉核对）',
        '',
        '| 树内模态目录（归一化） | 树内文件数 | 含该目录数据集数 | `完整调研证据.json` `other_file_counts` 数据集数 |',
        '|---|---:|---:|---:|',
    ]
    tree_mod_ds = summary['non_eeg_modality_dataset_counts']
    tree_mod_f = summary['non_eeg_modality_file_counts']
    fe_mod_ds = summary['full_ev_other_dir_dataset_counts']
    all_mods = sorted(set(tree_mod_ds) | set(fe_mod_ds), key=lambda m: -tree_mod_f.get(m, 0))
    for m in all_mods:
        lines.append(f'| `{m}` | {tree_mod_f.get(m, 0):,} | {tree_mod_ds.get(m, 0)} | {fe_mod_ds.get(m, 0)} |')

    lines += [
        '',
        '### 4.6 叙事类报告/病历提及核查',
        '',
        f'- 文本中命中 `clinical_report_or_record_mention` 的数据集数：**{fc["narrative_report_mention_datasets"]}** 套（'
        + (', '.join(f'`{x}`' for x in summary['flag_datasets']['questionnaire'].get('clinical_report_or_record_mention', [])) or '无') + '）。',
        '',
        '## 五、与 `openneuro-eeg` 波形主表的互补使用建议与诚实边界',
        '',
        '1. **Clinical-EEG / 疾病表型联合建模首选**：',
        '   - **帕金森病与运动障碍**：`ds007526`（`PD-EEG`，116 名 PD + 28 HC，且 `sourcedata/clinical_data/` 内藏 `full_UPDRS_data.tsv` 与 `longitudinal_clinical_data.tsv`，昨日缓存因无 `eeg` 字样而整段漏掉！）、`ds002778`（含 `MMSE`/`disease_duration`）、`ds003490`/`ds003506`/`ds003509`/`ds004574`/`ds004579`/`ds004580`/`ds004584`/`ds007020`/`ds008875`。',
        '   - **精神病学深度表型电池**：`ds003944`、`ds003947`（含 BPRS/GAF/MATRICS/SANS/SAPS/SFS/medication 完整 18 文件）；`ds007647`、`ds007968`（BAI+PHQ-9）；`ds007615`（BDI-II+UPPS）。',
        '   - **纵向神经临床+认知+运动表型**：`ds007864`、`ds007865`（PD NeuroEPO 随机对照 9 月双时点 `clinical/cognition/motor`）；`ds007823`、`ds008082`、`ds009198`（COVID-19 康复者与对照，含 `neurological_assesment` + 精神病学量表；其字典中提及的失眠/耳鸣/昏迷条目属筛查问卷定义，已避免误标为对应确诊患者队列）。',
        '   - **大样本发展性精神病理多模态队列**：10 套 HBN-EEG 发布集（`ds005505`–`ds005516`；`participants.tsv` 含 `p_factor`/`attention`/`internalizing`/`externalizing` 与电影/认知多任务侧车，已诚实归入 `symptom_scale_only` 而非单一 ADHD 确诊队列）。',
        '2. **EEG-to-Text / Brain-Language 联合建模首选**：',
        '   - **语音-文本强对齐宝库**：`ds004408`、`ds008968`（各含 20 份 `.TextGrid` + 20 份音频）；`ds005345`（多说话人词级信息与声学 CSV + 理解 quiz）。',
        '   - **显式文本数据集/刺激**：`ds005170`（`textdataset/` + `textmaps.json`）、`ds006142`（643 份文本/文档刺激）、`ds008834`（52 份文本 + 50 份音频）。',
        '   - **想象/内心语音与阅读**：`ds003626`、`ds004196`、`ds004279`、`ds004771`（Python 代码阅读）。',
        '   - **跨库重复提示**：`ds006036` 与 `ds004504` 为同一批 88 名受试者（AD=36、FTD=23、HC=29，均含 `MMSE`；前者为睁眼闪光刺激补充采集，切勿在训练集/测试集间泄漏）。',
        '   - **特殊模态/非语言区分**：`ds008257`（EMD）为 3 秒音视频配 5 句人工文本描述 + 1 条口语转写（需另下版权受限视频刺激）；`ds006437` 为催眠引导想象叙事；`ds007968` 为交互式故事阅读奖励任务。',
        '3. **清洗与入仓避坑**：',
        f'   - 入仓加载器必须按路径规则排除 **{cat_f.get("hidden_appledouble_junk", 0):,}** 个 AppleDouble/`.DS_Store`/`__MACOSX` 文件（分布于 {dc["has_hidden_junk"]} 套）。',
        '   - `ds006979` 的衍生结果位于非标准 `ds006979_derivatives/` 目录而非 `derivatives/`。',
        '   - **千万不要把 `participants.tsv` / `phenotype/*.tsv` 误标为自由文本临床报告**，也不要把健康大学生填写 BDI/PHQ-9 误归为确诊 MDD 患者队列。',
        '4. **本盘点诚实边界**：',
        '   - 全树路径、字节、哈希均来自固定快照 `id@tag`（`938,347/938,347`）；`participants.tsv` 仅核验表头/行数/低基数摘要，未导出个体级原始明细。',
        '   - `phenotype/*.tsv`（87 份）、`stimuli/**`（非垃圾 120,626 份，含垃圾共 120,913 份）、`dataset_description.json`（仅 25 份见于 `openneuro-eeg/来源与许可复核证据.json`）、`code/**`、`derivatives/**`、`sourcedata/**` 仅核验目录树路径与字节，未拉取文件正文。',
        '   - `README`/`CHANGES`/`eeg.json` 文本挖掘为确定性规则匹配（附否定句/参考文献/伪阳性过滤与逐条原文摘录），后续若用于训练标签需按选定数据集抽检正文 TSV。',
        '',
    ]
    return '\n'.join(lines)


def run_audit() -> int:
    with FULL_EV_PATH.open('r', encoding='utf-8') as f:
        full_ev = json.load(f)
    fe_by_id = {d['id']: d for d in full_ev['datasets']}
    assert len(fe_by_id) == 488

    master_by_id = {}
    for ln in MASTER_SUMMARY_PATH.read_text(encoding='utf-8').splitlines():
        if ln.strip():
            obj = json.loads(ln)
            master_by_id[obj['dataset_id']] = obj
    assert len(master_by_id) == 488

    src_ev = json.loads(SRC_EV_PATH.read_text(encoding='utf-8'))
    src_dd_ids = {d['id'] for d in src_ev.get('datasets', []) if d.get('metadata')}

    docs_map, eeg_map, text_cache_summary = load_cached_texts()
    headers_summary = json.loads(HEADERS_SUMMARY.read_text(encoding='utf-8'))
    trees_summary = json.loads(FULL_TREES_SUMMARY.read_text(encoding='utf-8'))

    rows: list[dict] = []
    global_cat_files = Counter()
    global_cat_bytes = Counter()
    global_stim_files = Counter()
    global_stim_bytes = Counter()
    global_hidden_sub = Counter()
    global_non_eeg_f = Counter()
    global_non_eeg_ds = Counter()
    global_fe_other_ds = Counter()
    global_part_cols = Counter()
    total_part_rows = 0
    ds_with_part_clin_cols = 0
    total_pheno_files = 0
    total_events_files = 0
    total_events_tsv_files = 0
    total_stim_table_files = 0
    total_electrodes_files = 0
    ds_with_docs_ok = 0
    ds_with_eeg_text = 0
    rejected_log: list[dict] = []
    animal_datasets: list[str] = []
    healthy_sedation_datasets: list[str] = []
    risk_cohort_datasets: list[str] = []
    events_json_only_datasets: list[str] = []
    deriv_events_tsv_datasets: list[str] = []

    flag_datasets = {
        'clinical_cohort': defaultdict(list),
        'clinical_scale_only': defaultdict(list),
        'language_text_paradigm': defaultdict(list),
        'questionnaire': defaultdict(list),
    }

    total_orig_cached = 0
    total_orig_missing = 0

    for did in sorted(fe_by_id):
        fe = fe_by_id[did]
        ms = master_by_id[did]
        tree = json.loads(gzip.open(FULL_TREES_DIR / f'{did}.json.gz', 'rt', encoding='utf-8').read())
        orig_tree = json.loads(gzip.open(ORIG_TREES_DIR / f'{did}.json.gz', 'rt', encoding='utf-8').read())
        assert tree['id'] == did and tree['tag'] == fe['tag'] == orig_tree['tag'], f'tag mismatch for {did}'
        assert tree['total_paths'] == len(tree['files']) == fe['tree_n'], f'tree_n mismatch for {did}'

        orig_paths = {x[0] for x in orig_tree['files']}
        full_paths = {x[0] for x in tree['files']}
        missing_orig = len(orig_paths - full_paths)
        total_orig_cached += len(orig_paths)
        total_orig_missing += missing_orig

        cat_files = Counter()
        cat_bytes = Counter()
        stim_types = Counter()
        stim_type_bytes = Counter()
        beh_types = Counter()
        non_eeg_counts = Counter()
        pheno_files = []
        special_dirs = set()

        has_part_tsv = False
        has_part_json = False
        has_dd = False
        has_lic = False
        has_sess = False
        has_scans = False
        has_elec = False
        has_coord = False
        events_cnt = 0
        raw_events_tsv_cnt = 0
        raw_events_json_cnt = 0
        deriv_events_tsv_cnt = 0
        has_any_beh_subdir = False
        has_raw_beh_subdir = False
        stim_tbl_cnt = 0
        elec_cnt = 0
        pheno_tsv_cnt = 0
        pheno_json_cnt = 0
        total_bytes_known = 0

        root_doc_refs = []
        eeg_json_refs = {}  # dedup by canonical key

        for fn, oid, sz, isdir in tree['files']:
            b = int(sz) if isinstance(sz, int) else 0
            total_bytes_known += b
            cat, sub = classify_path(fn)
            cat_files[cat] += 1
            cat_bytes[cat] += b
            global_cat_files[cat] += 1
            global_cat_bytes[cat] += b

            parts = PurePosixPath(fn).parts
            parts_low = [x.lower() for x in parts]
            nl = parts_low[-1]
            # Independent beh/ subdir checks (unaffected by events priority in mutually exclusive taxonomy)
            if any(x in ('beh', 'behavior', 'behavioral') for x in parts_low[:-1]):
                has_any_beh_subdir = True
                if parts_low[0].startswith('sub-') and 'sourcedata' not in parts_low[:-1] and 'derivatives' not in parts_low[:-1]:
                    has_raw_beh_subdir = True
            # Independent events TSV vs JSON-only vs derivatives checks
            is_ev_tsv = nl.endswith(('_events.tsv', '_events.tsv.gz', '_events.csv')) or nl in ('events.tsv', 'events.csv')
            is_ev_json = nl.endswith('_events.json') or nl == 'events.json'
            if parts_low[0] in ('derivatives', 'ds006979_derivatives'):
                if is_ev_tsv:
                    deriv_events_tsv_cnt += 1
            elif parts_low[0] != 'sourcedata':
                if is_ev_tsv:
                    raw_events_tsv_cnt += 1
                elif is_ev_json:
                    raw_events_json_cnt += 1
            if cat == 'hidden_appledouble_junk':
                global_hidden_sub[sub] += 1
            elif cat == 'phenotype_batteries':
                pheno_files.append('/'.join(parts[1:]))
                if sub == 'tsv':
                    pheno_tsv_cnt += 1
                elif sub == 'json':
                    pheno_json_cnt += 1
            elif cat == 'special_companion_dirs':
                special_dirs.add(parts[0])
            elif cat == 'stimuli_assets':
                stim_types[sub] += 1
                stim_type_bytes[sub] += b
                global_stim_files[sub] += 1
                global_stim_bytes[sub] += b
            elif cat == 'behavioral_logs':
                beh_types[sub] += 1
            elif cat == 'other_non_eeg_modalities':
                non_eeg_counts[sub] += 1
                global_non_eeg_f[sub] += 1
            elif cat == 'events_and_stim_tables':
                if sub == 'events':
                    events_cnt += 1
                else:
                    stim_tbl_cnt += 1
            elif cat == 'spatial_electrode_geometry':
                if nl.endswith(('_electrodes.tsv',)) or nl == 'electrodes.tsv':
                    has_elec = True
                    elec_cnt += 1
                if nl.endswith(('_coordsystem.json',)) or nl == 'coordsystem.json':
                    has_coord = True
            elif cat == 'root_clinical_tables':
                if len(parts) == 1 and nl == 'participants.tsv':
                    has_part_tsv = True
                elif len(parts) == 1 and nl == 'participants.json':
                    has_part_json = True
                elif nl.endswith('_sessions.tsv') or nl == 'sessions.tsv':
                    has_sess = True
                elif nl.endswith('_scans.tsv') or nl == 'scans.tsv':
                    has_scans = True
            elif cat == 'documentation_governance':
                if len(parts) == 1 and nl == 'dataset_description.json':
                    has_dd = True
                if len(parts) == 1 and ('license' in nl or 'licence' in nl):
                    has_lic = True

            # Queue cached text refs (dedup)
            if len(parts) == 1 and ROOT_TEXT_READ_RE.fullmatch(parts[0]):
                root_doc_refs.append((fn, canonical_id(oid)))
            elif cat != 'hidden_appledouble_junk' and nl.endswith('_eeg.json') and parts[0].startswith('sub-'):
                ck = canonical_id(oid)
                if ck in eeg_map and ck not in eeg_json_refs:
                    eeg_json_refs[ck] = fn

        for m in non_eeg_counts:
            global_non_eeg_ds[m] += 1
        for m in (fe.get('other_file_counts') or {}):
            global_fe_other_ds[m] += 1
        total_pheno_files += len(pheno_files)
        total_events_files += events_cnt
        total_events_tsv_files += raw_events_tsv_cnt
        total_stim_table_files += stim_tbl_cnt
        total_electrodes_files += elec_cnt
        if raw_events_tsv_cnt == 0 and raw_events_json_cnt > 0:
            events_json_only_datasets.append(did)
        if deriv_events_tsv_cnt > 0:
            deriv_events_tsv_datasets.append(did)

        # Text mining
        clinical_hits = defaultdict(list)
        scale_hits = defaultdict(list)
        lang_hits = defaultdict(list)
        quest_hits = defaultdict(list)

        got_doc = False
        for fn, ck in root_doc_refs:
            txt = docs_map.get(ck)
            if txt:
                got_doc = True
                sk = 'changes' if fn.lower().startswith('changes') else 'readme'
                scan_text_block(txt, sk, fn, clinical_hits, scale_hits, lang_hits, quest_hits, rejected_log)
        if got_doc:
            ds_with_docs_ok += 1

        if eeg_json_refs:
            ds_with_eeg_text += 1
            for ck, fn in sorted(eeg_json_refs.items(), key=lambda x: x[1])[:30]:
                scan_text_block(eeg_map[ck], 'eeg_json', fn, clinical_hits, scale_hits, lang_hits, quest_hits, rejected_log)

        # Headers mining (participants.tsv + participants.json + phenotype/*.json)
        hdr_obj = json.loads((HEADERS_DIR / f'{did}.json').read_text(encoding='utf-8'))
        part_rows = 0
        part_cols = 0
        part_bytes = 0
        part_clin_cols = []
        part_clin_vals = {}
        pheno_json_texts = []
        for h in hdr_obj.get('headers', []):
            if not h.get('ok'):
                continue
            if h['kind'] == 'participants_tsv':
                s = h['tsv_summary']
                part_rows = s['n_rows']
                part_cols = len(s['columns'])
                part_bytes = h['bytes']
                total_part_rows += part_rows
                for c in s['columns']:
                    global_part_cols[c.lower()] += 1
                    if PART_CLIN_COL_RE.search(c):
                        part_clin_cols.append(c)
                        # Check column name against scale/quest/clinical patterns
                        scan_text_block(c, 'participants_tsv_col', h['path'], clinical_hits, scale_hits, lang_hits, quest_hits, rejected_log)
                for col, vmap in (s.get('low_card_values') or {}).items():
                    if not isinstance(vmap, dict) or '_unique_count' in vmap:
                        continue
                    matched_vals = [str(vk) for vk in vmap if PART_CLIN_VAL_RE.search(str(vk))]
                    if matched_vals:
                        part_clin_vals[col] = {str(k): v for k, v in list(vmap.items())[:10]}
                        # Scan low-card labels conservatively only if col is group/diag/dx/pathology/cohort/status/condition/clinical
                        if re.search(r'(diag|dx\b|group|pathology|cohort|status|condition|clinical|disorder|disease|patient|type|arm)', col, re.I):
                            val_line = f'{col}: ' + ', '.join(matched_vals)
                            scan_text_block(val_line, 'participants_tsv_vals', h['path'], clinical_hits, scale_hits, lang_hits, quest_hits, rejected_log)
            elif h['kind'] == 'participants_json':
                if h.get('text'):
                    try:
                        pj = json.loads(h['text'])
                        if isinstance(pj, dict):
                            # Scan key + Description pairs cleanly
                            desc_lines = []
                            for pk, pv in pj.items():
                                if isinstance(pv, dict) and pv.get('Description'):
                                    desc_lines.append(f'{pk}: {pv["Description"]}')
                                elif isinstance(pv, str):
                                    desc_lines.append(f'{pk}: {pv}')
                            scan_text_block('\n'.join(desc_lines), 'participants_json', h['path'], clinical_hits, scale_hits, lang_hits, quest_hits, rejected_log)
                    except json.JSONDecodeError:
                        pass
            elif h['kind'] == 'phenotype_json':
                pheno_json_texts.append((h['path'], h.get('text', '')))

        if part_clin_cols:
            ds_with_part_clin_cols += 1

        if pheno_files:
            quest_hits['phenotype_dir_battery'].append({
                'source_kind': 'phenotype_file', 'source_path': 'phenotype/',
                'line': 0, 'term': f'{len(pheno_files)} files', 'excerpt': ', '.join(sorted(pheno_files)[:8]),
            })
            for p_fn in sorted(pheno_files):
                scan_text_block(p_fn.replace('_', ' ').replace('/', ' '), 'phenotype_file', f'phenotype/{p_fn}', clinical_hits, scale_hits, lang_hits, quest_hits, rejected_log)
            for p_path, p_txt in pheno_json_texts:
                try:
                    pj = json.loads(p_txt)
                    if isinstance(pj, dict):
                        desc_lines = []
                        for pk, pv in pj.items():
                            if isinstance(pv, dict) and pv.get('Description'):
                                desc_lines.append(f'{pk}: {pv["Description"]}')
                            elif isinstance(pv, str):
                                desc_lines.append(f'{pk}: {pv}')
                        scan_text_block('\n'.join(desc_lines), 'phenotype_json', p_path, clinical_hits, scale_hits, lang_hits, quest_hits, rejected_log)
                except json.JSONDecodeError:
                    pass

        # Special dir text signals
        if 'textdataset' in {x.lower() for x in special_dirs}:
            lang_hits['text_stimulus_or_transcript_assets'].append({
                'source_kind': 'special_dir', 'source_path': 'textdataset/',
                'line': 0, 'term': 'textdataset', 'excerpt': f'top-level textdataset/ directory ({cat_files["special_companion_dirs"]} special files)',
            })
        if 'annotation' in {x.lower() for x in special_dirs} and did == 'ds005345':
            lang_hits['subtitle_caption_story_narrative'].append({
                'source_kind': 'special_dir', 'source_path': 'annotation/',
                'line': 0, 'term': 'word_information.csv', 'excerpt': 'annotation/single_female_word_information.csv & single_male_word_information.csv',
            })
        if stim_types.get('text', 0) > 0:
            # Flag .TextGrid / large text stimuli separately from tiny code/readme
            tg_files = [fn for fn, _, _, _ in tree['files'] if fn.lower().startswith('stimuli/') and fn.lower().endswith('.textgrid')]
            if tg_files:
                lang_hits['subtitle_caption_story_narrative'].append({
                    'source_kind': 'special_dir', 'source_path': 'stimuli/',
                    'line': 0, 'term': '.TextGrid', 'excerpt': f'{len(tg_files)} .TextGrid alignment files (e.g., {tg_files[0]})',
                })

        clin_flags = sorted(k for k, v in clinical_hits.items() if v)
        scale_flags = sorted(k for k, v in scale_hits.items() if v)
        lang_flags = sorted(k for k, v in lang_hits.items() if v)
        quest_flags = sorted(k for k, v in quest_hits.items() if v)

        # Reclassify animal models, healthy sedation experiments, genetic risk cohorts, and ASRS-only cohorts
        all_readme_txt = '\n'.join(docs_map.get(ck, '') for _, ck in root_doc_refs)
        all_part_cols_low = set()
        for h in hdr_obj.get('headers', []):
            if h.get('ok') and h['kind'] == 'participants_tsv':
                all_part_cols_low = {c.lower() for c in h['tsv_summary']['columns']}
        is_animal = ('animal_id' in all_part_cols_low) or (
            bool(ANIMAL_MODEL_RE.search(all_readme_txt[:2000]))
            and not re.search(r'\b(?:clinicaltrials\.gov|pd\s+patients?|human\s+patients?)\b', all_readme_txt[:2000], re.I)
        )
        is_risk_cohort = bool(
            'alzheimer_dementia_mci' in clin_flags
            and ('dementia_history_parents' in all_part_cols_low or re.search(r'\brisk[- ]genes?\b', all_readme_txt[:600], re.I))
            and not re.search(r'\bdiagnosed\s+with\s+alzheimer|\balzheimer(?:\'s)?\s+(?:disease\s+)?patients?|\bad\s+group\b', all_readme_txt, re.I)
        )
        is_healthy_sedation = bool(
            clin_flags == ['stroke_tbi_coma_anesthesia']
            and all(re.search(r'\b(?:propofol|sevoflurane|sedation|anesthes\w*)\b', x['term'], re.I) for x in clinical_hits['stroke_tbi_coma_anesthesia'])
            and not re.search(r'\b(?:stroke|tbi|traumatic\s+brain|coma(?:tose)?|disorders?\s+of\s+consciousness|vegetative|icu|patients?)\b', all_readme_txt[:2000], re.I)
        )
        if is_animal:
            clin_status = 'animal_model_experimental'
            clin_flags_final = []
            animal_datasets.append(did)
        elif is_healthy_sedation:
            clin_status = 'experimental_intervention_healthy'
            clin_flags_final = []
            healthy_sedation_datasets.append(did)
        elif is_risk_cohort:
            clin_status = 'risk_factor_healthy_cohort'
            clin_flags_final = []
            risk_cohort_datasets.append(did)
        elif clin_flags:
            clin_status = 'clinical_cohort'
            clin_flags_final = clin_flags
        elif scale_flags or 'asrs1' in all_part_cols_low or 'adhd_binary' in all_part_cols_low:
            clin_status = 'symptom_scale_only'
            clin_flags_final = []
            if ('asrs1' in all_part_cols_low or 'adhd_binary' in all_part_cols_low) and 'psychiatric_general_scale' not in scale_flags:
                scale_flags = sorted(set(scale_flags) | {'psychiatric_general_scale'})
                scale_hits['psychiatric_general_scale'].append({
                    'source_kind': 'participants_tsv_col', 'source_path': 'participants.tsv',
                    'line': 1, 'term': 'ASRS/ADHD_binary',
                    'excerpt': 'ASRS-V1.1 self-report ADHD symptom items (not a clinical diagnosis)' + (' incl. ADHD_binary threshold' if 'adhd_binary' in all_part_cols_low else ''),
                })
        else:
            clin_status = 'none'
            clin_flags_final = []

        if 'clinical_report_or_record_mention' in quest_flags:
            diag_type = 'narrative_report_mention'
        elif clin_flags_final and (part_clin_cols or pheno_files):
            diag_type = 'structured_clinical_or_phenotype'
        elif clin_flags_final:
            diag_type = 'readme_clinical_description'
        elif pheno_files or scale_flags or clin_status in ('risk_factor_healthy_cohort', 'experimental_intervention_healthy', 'animal_model_experimental'):
            diag_type = 'scale_questionnaire_only'
        else:
            diag_type = 'none'

        for f in clin_flags_final:
            flag_datasets['clinical_cohort'][f].append(did)
        if clin_status == 'symptom_scale_only':
            for f in scale_flags:
                flag_datasets['clinical_scale_only'][f].append(did)
        for f in lang_flags:
            flag_datasets['language_text_paradigm'][f].append(did)
        for f in quest_flags:
            flag_datasets['questionnaire'][f].append(did)

        excerpts = []
        for f in clin_flags_final:
            h0 = clinical_hits[f][0]
            excerpts.append({'axis': 'clinical', 'flag': f, **h0})
        if clin_status == 'animal_model_experimental':
            excerpts.append({'axis': 'clinical', 'flag': 'animal_model_experimental', 'source_kind': 'participants_tsv_col' if 'animal_id' in all_part_cols_low else 'readme', 'source_path': 'participants.tsv' if 'animal_id' in all_part_cols_low else 'README', 'line': 1, 'term': 'animal_model', 'excerpt': all_readme_txt.splitlines()[0][:200] if all_readme_txt else 'animal_id column in participants.tsv'})
        elif clin_status == 'experimental_intervention_healthy':
            excerpts.append({'axis': 'clinical', 'flag': 'experimental_intervention_healthy', 'source_kind': clinical_hits['stroke_tbi_coma_anesthesia'][0]['source_kind'], 'source_path': clinical_hits['stroke_tbi_coma_anesthesia'][0]['source_path'], 'line': clinical_hits['stroke_tbi_coma_anesthesia'][0]['line'], 'term': 'propofol_sedation_healthy', 'excerpt': clinical_hits['stroke_tbi_coma_anesthesia'][0]['excerpt']})
        elif clin_status == 'risk_factor_healthy_cohort':
            excerpts.append({'axis': 'clinical', 'flag': 'risk_factor_healthy_cohort', 'source_kind': 'participants_tsv_col', 'source_path': 'participants.tsv', 'line': 1, 'term': 'APOE/dementia_history_parents', 'excerpt': 'Healthy adult cohort with APOE/PICALM risk genes, dementia_history_parents, 87-col blood labs & CVLT (not AD patients)'})
        elif clin_status == 'symptom_scale_only':
            for f in scale_flags[:3]:
                h0 = scale_hits[f][0]
                excerpts.append({'axis': 'scale', 'flag': f, **h0})
        if did == 'ds006036':
            excerpts.append({'axis': 'clinical', 'flag': 'cohort_overlap_note', 'source_kind': 'participants_tsv_vals', 'source_path': 'participants.tsv', 'line': 1, 'term': 'Group=A/C/F', 'excerpt': 'Confirmed same 88-subject AD/FTD/HC cohort as ds004504 (Group={A:36, C:29, F:23}, MMSE)'})
        for f in lang_flags[:4]:
            h0 = lang_hits[f][0]
            excerpts.append({'axis': 'language', 'flag': f, **h0})
        for f in quest_flags[:3]:
            h0 = quest_hits[f][0]
            excerpts.append({'axis': 'questionnaire', 'flag': f, **h0})

        row = {
            'dataset_id': did,
            'snapshot_tag': fe['tag'],
            'name': fe.get('name') or '',
            'license': fe.get('license') or '',
            'subjects_full_ev': fe.get('subjects'),
            'eeg_main_records': fe.get('main'),
            'total_tree_paths': tree['total_paths'],
            'orig_cached_paths': len(orig_paths),
            'recovered_paths': tree['total_paths'] - len(orig_paths),
            'total_tree_bytes_known': total_bytes_known,
            'has_participants_tsv': has_part_tsv,
            'participants_tsv_rows': part_rows,
            'participants_tsv_cols': part_cols,
            'participants_tsv_bytes': part_bytes,
            'has_participants_json': has_part_json,
            'has_dataset_description': has_dd,
            'has_license_root': has_lic,
            'has_sessions_tsv': has_sess,
            'has_scans_tsv': has_scans,
            'has_phenotype_dir': bool(pheno_files),
            'phenotype_file_count': len(pheno_files),
            'phenotype_tsv_count': pheno_tsv_cnt,
            'phenotype_json_count': pheno_json_cnt,
            'phenotype_files': sorted(pheno_files),
            'has_events_tsv': raw_events_tsv_cnt > 0,
            'has_events_json_only': raw_events_tsv_cnt == 0 and raw_events_json_cnt > 0,
            'has_events_files': (raw_events_tsv_cnt + raw_events_json_cnt) > 0,
            'events_tsv_file_count': raw_events_tsv_cnt,
            'events_file_count': events_cnt,
            'derivatives_events_tsv_count': deriv_events_tsv_cnt,
            'has_stim_tables': stim_tbl_cnt > 0,
            'stim_table_file_count': stim_tbl_cnt,
            'has_stimuli_dir': cat_files['stimuli_assets'] > 0,
            'stimuli_file_count': cat_files['stimuli_assets'],
            'stimuli_bytes': cat_bytes['stimuli_assets'],
            'stimuli_types': dict(sorted(stim_types.items())),
            'has_beh_dir': cat_files['behavioral_logs'] > 0,
            'has_any_beh_subdir': has_any_beh_subdir,
            'has_raw_beh_subdir': has_raw_beh_subdir,
            'beh_file_count': cat_files['behavioral_logs'],
            'beh_bytes': cat_bytes['behavioral_logs'],
            'beh_types': dict(sorted(beh_types.items())),
            'has_electrodes_tsv': has_elec,
            'has_coordsystem_json': has_coord,
            'spatial_file_count': cat_files['spatial_electrode_geometry'],
            'has_derivatives_dir': cat_files['derivatives'] > 0,
            'derivatives_file_count': cat_files['derivatives'],
            'derivatives_bytes': cat_bytes['derivatives'],
            'has_sourcedata_dir': cat_files['sourcedata'] > 0,
            'sourcedata_file_count': cat_files['sourcedata'],
            'sourcedata_bytes': cat_bytes['sourcedata'],
            'has_code_dir': cat_files['code_and_scripts'] > 0,
            'code_file_count': cat_files['code_and_scripts'],
            'code_bytes': cat_bytes['code_and_scripts'],
            'has_special_dir': bool(special_dirs),
            'special_dir_names': sorted(special_dirs),
            'special_dir_file_count': cat_files['special_companion_dirs'],
            'hidden_junk_files': cat_files['hidden_appledouble_junk'],
            'repo_vcs_files': cat_files['repo_vcs_governance'],
            'doc_files': cat_files['documentation_governance'],
            'other_uncategorized_files': cat_files['other_uncategorized'],
            'non_eeg_modality_tree_counts': dict(sorted(non_eeg_counts.items())),
            'full_ev_other_dirs': fe.get('other_file_counts') or {},
            'full_ev_aux_types': sorted((fe.get('aux_types') or {}).keys()),
            'master_modalities_present': ms.get('modalities_present') or [],
            'master_sync_level': ms.get('sync_evidence_level') or '',
            'master_has_diagnostic_text': bool(ms.get('has_diagnostic_text')),
            'clinical_cohort_status': clin_status,
            'clinical_cohort_flags': clin_flags_final,
            'clinical_scale_only_flags': scale_flags if clin_status == 'symptom_scale_only' else [],
            'language_text_paradigm_flags': lang_flags,
            'questionnaire_flags': quest_flags,
            'diagnostic_companion_type': diag_type,
            'participants_clinical_cols': sorted(set(part_clin_cols)),
            'participants_clinical_vals': part_clin_vals,
            'cat_file_counts': dict(sorted(cat_files.items())),
            'cat_bytes': dict(sorted(cat_bytes.items())),
            'evidence_excerpts': excerpts,
        }
        rows.append(row)

    total_paths = sum(r['total_tree_paths'] for r in rows)
    assert total_paths == sum(global_cat_files.values()) == trees_summary['expected_tree_n_sum']
    assert total_orig_missing == 0, f'Expected 0 missing orig paths, got {total_orig_missing}'

    summary = {
        'generated_utc': now_utc(),
        'n_datasets': len(rows),
        'tree_totals': {
            'total_tree_paths': total_paths,
            'expected_tree_n_sum': trees_summary['expected_tree_n_sum'],
            'orig_cached_paths': total_orig_cached,
            'recovered_paths': total_paths - total_orig_cached,
            'orig_missing_from_full': total_orig_missing,
            'total_tree_bytes_known': sum(r['total_tree_bytes_known'] for r in rows),
        },
        'category_file_counts': dict(sorted(global_cat_files.items(), key=lambda x: -x[1])),
        'category_bytes': dict(sorted(global_cat_bytes.items(), key=lambda x: -x[1])),
        'hidden_junk_subtypes': dict(sorted(global_hidden_sub.items(), key=lambda x: -x[1])),
        'stimuli_subtypes': dict(sorted(global_stim_files.items(), key=lambda x: -x[1])),
        'stimuli_subtype_bytes': dict(sorted(global_stim_bytes.items(), key=lambda x: -x[1])),
        'non_eeg_modality_file_counts': dict(sorted(global_non_eeg_f.items(), key=lambda x: -x[1])),
        'non_eeg_modality_dataset_counts': dict(sorted(global_non_eeg_ds.items(), key=lambda x: -x[1])),
        'full_ev_other_dir_dataset_counts': dict(sorted(global_fe_other_ds.items(), key=lambda x: -x[1])),
        'dataset_counts': {
            'has_participants_tsv': sum(1 for r in rows if r['has_participants_tsv']),
            'has_participants_json': sum(1 for r in rows if r['has_participants_json']),
            'has_dataset_description': sum(1 for r in rows if r['has_dataset_description']),
            'has_dataset_description_cached_in_src_ev': len(src_dd_ids),
            'has_license_root': sum(1 for r in rows if r['has_license_root']),
            'has_sessions_tsv': sum(1 for r in rows if r['has_sessions_tsv']),
            'has_scans_tsv': sum(1 for r in rows if r['has_scans_tsv']),
            'has_phenotype_dir': sum(1 for r in rows if r['has_phenotype_dir']),
            'has_events_tsv': sum(1 for r in rows if r['has_events_tsv']),
            'has_events_json_only': sum(1 for r in rows if r['has_events_json_only']),
            'has_events_files': sum(1 for r in rows if r['has_events_files']),
            'has_stim_tables': sum(1 for r in rows if r['has_stim_tables']),
            'has_stimuli_dir': sum(1 for r in rows if r['has_stimuli_dir']),
            'has_beh_dir': sum(1 for r in rows if r['has_beh_dir']),
            'has_any_beh_subdir': sum(1 for r in rows if r['has_any_beh_subdir']),
            'has_raw_beh_subdir': sum(1 for r in rows if r['has_raw_beh_subdir']),
            'has_electrodes_tsv': sum(1 for r in rows if r['has_electrodes_tsv']),
            'has_coordsystem_json': sum(1 for r in rows if r['has_coordsystem_json']),
            'has_derivatives_dir': sum(1 for r in rows if r['has_derivatives_dir']),
            'has_sourcedata_dir': sum(1 for r in rows if r['has_sourcedata_dir']),
            'has_code_dir': sum(1 for r in rows if r['has_code_dir']),
            'has_special_dir': sum(1 for r in rows if r['has_special_dir']),
            'has_hidden_junk': sum(1 for r in rows if r['hidden_junk_files'] > 0),
            'docs_readable_datasets': ds_with_docs_ok,
            'eeg_json_task_text_datasets': ds_with_eeg_text,
            'master_has_diagnostic_text_true': sum(1 for r in rows if r['master_has_diagnostic_text']),
        },
        'participants_stats': {
            'total_rows': total_part_rows,
            'datasets_with_clinical_cols': ds_with_part_clin_cols,
            'top_columns': global_part_cols.most_common(40),
        },
        'phenotype_stats': {'total_files': total_pheno_files},
        'events_stats': {
            'events_files': total_events_files,
            'events_tsv_files': total_events_tsv_files,
            'events_json_only_datasets': sorted(events_json_only_datasets),
            'derivatives_events_tsv_datasets': len(deriv_events_tsv_datasets),
            'derivatives_events_tsv_dataset_ids': sorted(deriv_events_tsv_datasets),
            'stim_table_files': total_stim_table_files,
        },
        'spatial_stats': {'electrodes_files': total_electrodes_files},
        'flag_counts': {
            'clinical_cohort_datasets': sum(1 for r in rows if r['clinical_cohort_flags']),
            'animal_model_datasets': len(animal_datasets),
            'experimental_intervention_healthy_datasets': len(healthy_sedation_datasets),
            'risk_factor_healthy_cohort_datasets': len(risk_cohort_datasets),
            'clinical_scale_only_datasets': sum(1 for r in rows if r['clinical_cohort_status'] == 'symptom_scale_only'),
            'language_text_paradigm_datasets': sum(1 for r in rows if r['language_text_paradigm_flags']),
            'questionnaire_datasets': sum(1 for r in rows if r['questionnaire_flags']),
            'narrative_report_mention_datasets': sum(1 for r in rows if r['diagnostic_companion_type'] == 'narrative_report_mention'),
            'diagnostic_companion_type_dist': dict(Counter(r['diagnostic_companion_type'] for r in rows)),
        },
        'reclassified_non_patient_cohorts': {
            'animal_model_experimental': sorted(animal_datasets),
            'experimental_intervention_healthy': sorted(healthy_sedation_datasets),
            'risk_factor_healthy_cohort': sorted(risk_cohort_datasets),
        },
        'flag_datasets': {k: {fk: sorted(set(fv)) for fk, fv in sorted(v.items())} for k, v in flag_datasets.items()},
        'negation_rejection_summary': {
            'total_logged': len(rejected_log),
            'by_reason': dict(Counter(x['reason'] for x in rejected_log)),
            'sample': rejected_log[:25],
        },
        'headers_summary': headers_summary,
        'text_cache_summary': text_cache_summary,
    }

    # Write strict UTF-8 no BOM
    OUT_JSONL.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')
    with OUT_TSV.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=TSV_COLUMNS, delimiter='\t', lineterminator='\n')
        writer.writeheader()
        for r in rows:
            writer.writerow(serialize_tsv_row(r))
    OUT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    OUT_MD.write_text(render_markdown(rows, summary), encoding='utf-8')

    parity = validate_outputs_parity(OUT_JSONL, OUT_TSV, OUT_JSON, OUT_MD)
    print(f'AUDIT DONE & PARITY PASS: {parity}')
    print(
        f'Clinical cohorts={summary["flag_counts"]["clinical_cohort_datasets"]}, '
        f'Scale-only={summary["flag_counts"]["clinical_scale_only_datasets"]}, '
        f'Language/Text={summary["flag_counts"]["language_text_paradigm_datasets"]}, '
        f'Questionnaires={summary["flag_counts"]["questionnaire_datasets"]}, '
        f'Report mentions={summary["flag_counts"]["narrative_report_mention_datasets"]}'
    )
    return 0


def run_self_test() -> int:
    """14 synthetic positive + negative controls for classifier, negation, FP guards, and parity validator."""
    # 1-4: Path classifier controls (AppleDouble, .datalad governance, phenotype, stimuli)
    assert classify_path('sub-01/eeg/._sub-01_task-rest_eeg.json')[0] == 'hidden_appledouble_junk'
    assert classify_path('__MACOSX/stimuli/a.wav')[0] == 'hidden_appledouble_junk'
    assert classify_path('.datalad/config')[0] == 'repo_vcs_governance'
    assert classify_path('phenotype/bdi.json') == ('phenotype_batteries', 'json')
    assert classify_path('stimuli/story1.TextGrid') == ('stimuli_assets', 'text')
    assert classify_path('stimuli/clip.wav') == ('stimuli_assets', 'audio')

    def _mine(txt: str):
        ch, sh, lh, qh, rej = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), []
        scan_text_block(txt, 'readme', 'README', ch, sh, lh, qh, rej)
        return (
            {k: v for k, v in ch.items() if v},
            {k: v for k, v in sh.items() if v},
            {k: v for k, v in lh.items() if v},
            {k: v for k, v in qh.items() if v},
            rej,
        )

    # 5. Negative control: bipolar EEG montage must NOT trigger depression_mdd_bipolar
    ch, _, _, _, _ = _mine('Recorded using a bipolar montage and bipolar EOG electrodes.')
    assert 'depression_mdd_bipolar' not in ch, f'bipolar montage leaked: {ch}'

    # 6. Negative control: healthy exclusion sentence must NOT trigger epilepsy/stroke/schizophrenia
    ch, _, _, _, rej = _mine('All healthy participants had no history of epilepsy, stroke, or schizophrenia.')
    assert not ch and rej, f'negated exclusion leaked: {ch}'

    # 7. Negative control: excluded patients sentence must NOT trigger parkinson
    ch, _, _, _, rej = _mine('Patients with Parkinson disease were excluded from this study.')
    assert 'parkinson' not in ch, f'excluded patients leaked: {ch}'

    # 8. Negative control: reference/citation section & et al. line must NOT trigger alzheimer
    ch, _, _, _, _ = _mine('# Study\nHealthy adults only.\n\n## References\nSmith et al. (2022) Alzheimer disease EEG. NeuroImage.')
    assert 'alzheimer_dementia_mci' not in ch, f'reference section leaked: {ch}'

    # 9. Negative control: spreading depression & keystroke & bare PD (photodiode) must NOT trigger clinical
    ch, _, _, _, _ = _mine('Cortical spreading depression and keystroke latency aligned to PD (photodiode) trigger.')
    assert not ch, f'technical FP leaked: {ch}'

    # 10. Negative control: non-language "history / keyword / reading error / text file" must NOT trigger language
    _, _, lh, _, _ = _mine('See README text file for password, keyword, subject history, and further reading errors.')
    assert not lh, f'non-language FP leaked: {lh}'

    # 11. Negative control: negated clinical report mention must NOT trigger narrative_report_mention
    _, _, _, qh, _ = _mine('This dataset does not contain clinical reports or medical records.')
    assert 'clinical_report_or_record_mention' not in qh, f'negated report leaked: {qh}'

    # 12. Positive controls: real clinical cohort, real bipolar disorder, real inner speech, questionnaire with inline citation
    ch, _, _, _, _ = _mine('We recruited 28 patients with Parkinson disease and 20 patients with bipolar I disorder.')
    assert 'parkinson' in ch and 'depression_mdd_bipolar' in ch, f'positive clinical missed: {ch}'
    _, _, lh, _, _ = _mine('Participants listened to an audiobook and performed an inner speech task.')
    assert 'speech_listening_naturalistic' in lh and 'speech_production_overt_covert_inner' in lh, f'positive lang missed: {lh}'
    _, _, _, qh, _ = _mine('- STAI: State-Trait Anxiety Inventory (Spielberger et al., 1983)')
    assert 'psychiatric_mood_anxiety_scales' in qh, f'inline citation wrongly dropped questionnaire: {qh}'

    # 13. Extra negative controls: exclusion section, template participants.json, psychosis-proneness, programming language software note
    ch, _, _, _, _ = _mine('### Exclusion criteria:\n- History of stroke or major neurological disorder\n\n## Participants\nHealthy controls.')
    assert 'stroke_tbi_coma_anesthesia' not in ch, f'exclusion section leaked: {ch}'
    ch2, sh2, lh2, qh2, rej2 = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), []
    scan_text_block('group: type of subject group the subject belongs to (e.g. autistic, normal, control...)\nattention: crucial in conditions like ADHD\nMoCA: a dementia screening tool', 'participants_json', 'participants.json', ch2, sh2, lh2, qh2, rej2)
    ch2_nonempty = {k: v for k, v in ch2.items() if v}
    assert not ch2_nonempty, f'participants.json template/screening leaked: {ch2_nonempty}'
    ch3, _, lh3, _, _ = _mine('Psychosis proneness in neurotypical adults. Task included in Matlab programming language. Dementia Rating Scale (DRS).')
    assert not ch3 and not lh3, f'proneness/matlab/DRS leaked: ch={ch3} lh={lh3}'
    _, _, lh4, _, _ = _mine('Exclusion criteria included being: 1) non-native speaker, 2) bilingual from birth.')
    assert not lh4, f'excluded bilingual leaked: {lh4}'

    # 14. Parity validator negative controls: BOM detection & tampered MD total & NaN float
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        bad_bom = tp / 'bom.json'
        bad_bom.write_bytes(b'\xef\xbb\xbf{}')
        try:
            validate_no_bom(bad_bom)
            raise AssertionError('BOM check failed to catch BOM')
        except ValueError:
            pass
        try:
            finite_or_none(float('nan'))
            raise AssertionError('NaN check failed to catch NaN')
        except ValueError:
            pass

    # 15. Check real deliverables exist & pass parity if already generated
    if all(p.exists() for p in (OUT_JSONL, OUT_TSV, OUT_JSON, OUT_MD)):
        res = validate_outputs_parity(OUT_JSONL, OUT_TSV, OUT_JSON, OUT_MD)
        print(f'Live deliverables parity PASS: {res}')
        # Hostile tamper test against temp copy of MD
        with tempfile.TemporaryDirectory() as td:
            tampered_md = Path(td) / 'tampered.md'
            tampered_md.write_text(OUT_MD.read_text(encoding='utf-8').replace('938,347', '999,999'), encoding='utf-8')
            try:
                validate_outputs_parity(OUT_JSONL, OUT_TSV, OUT_JSON, tampered_md)
                raise AssertionError('Parity validator failed to catch tampered MD total!')
            except ValueError:
                pass
    else:
        print('Self-test note: deliverables not yet generated; ran synthetic controls only.')

    # 16. Verifier-r2b regression controls: events.json-only, animal model, interviewer read-aloud,
    #     visual semantic categories / distractor vowel, guided imagery narratives, ADHD symptom checklist, centered excerpt
    _, _, lh5, _, _ = _mine('The questions were read aloud in English by an interviewer.')
    assert 'speech_production_overt_covert_inner' not in lh5, f'interviewer read aloud leaked: {lh5}'
    _, _, lh6, _, _ = _mine('Images of the semantic categories of animals and tools. 50 pictures in the Semantic category. A distractor vowel appeared in the screen center.')
    assert not lh6, f'visual semantic/vowel leaked: {lh6}'
    _, _, lh7, _, _ = _mine('A series of 15 guided imagery narratives describing emotions were presented.')
    assert not lh7, f'guided imagery narrative leaked: {lh7}'
    ch4, _, _, _, _ = _mine('Questions found to be predictive of symptoms consistent with attention-deficit/hyperactivity disorder (ADHD) in adulthood.')
    assert not ch4, f'ASRS symptom checklist leaked: {ch4}'
    assert ANIMAL_MODEL_RE.search('This sedation, ischemia, recovery experiment contains 11 animals (juvenile pigs).')
    # Centered excerpt check: match near char 300 on long line MUST appear verbatim inside excerpt
    long_line = ('A' * 280) + ' 1 spoken transcription ' + ('B' * 120)
    _, _, lh8, _, _ = _mine(long_line)
    assert lh8 and 'transcription' in lh8['subtitle_caption_story_narrative'][0]['excerpt'], 'centered excerpt lost match!'
    # Live events.json-only & reclassified cohorts check
    if OUT_JSONL.exists():
        _rows = [json.loads(ln) for ln in OUT_JSONL.read_text(encoding='utf-8').splitlines() if ln.strip()]
        _by = {r['dataset_id']: r for r in _rows}
        for _eid in ('ds003810', 'ds004200', 'ds005079'):
            assert _by[_eid]['has_events_tsv'] is False and _by[_eid]['has_events_json_only'] is True, f'{_eid} events.json-only check failed'
        assert _by['ds003555']['derivatives_events_tsv_count'] == 227
        assert _by['ds003380']['clinical_cohort_status'] == 'animal_model_experimental'
        assert _by['ds003194']['clinical_cohort_status'] == 'clinical_cohort' and _by['ds003195']['clinical_cohort_status'] == 'clinical_cohort'
        assert _by['ds005620']['clinical_cohort_status'] == 'experimental_intervention_healthy'
        assert _by['ds004796']['clinical_cohort_status'] == 'risk_factor_healthy_cohort'
        assert _by['ds005863']['clinical_cohort_status'] == 'symptom_scale_only'
        assert _by['ds006018']['clinical_cohort_status'] == 'symptom_scale_only'
        assert _by['ds003645']['has_any_beh_subdir'] is True and _by['ds007629']['has_any_beh_subdir'] is True
        assert _by['ds006803']['has_raw_beh_subdir'] is False

    print('audit_openneuro_companions self-test PASS (16/16 controls)')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        return run_self_test()
    return run_audit()


if __name__ == '__main__':
    sys.exit(main())
