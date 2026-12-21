"""Render a version-pinned, metadata-only Markdown survey from audit evidence."""
from collections import Counter
import argparse
import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SHAPES = ('continuous', 'epoched', 'discontinuous', '?')
STATES = ('aux-present', 'eeg-only-listed', 'conflict', 'indeterminate')
AUX_MODES = ('typed-channel-table', 'sidecar-only', 'conflict')
PHYS_STATES = ('eeg-linked-metadata', 'eeg-name-match-only', 'ambiguous', 'no-eeg-match')
CROSS = ('same-file-only', 'separate-linked-only', 'both', 'no-link-established')
PHYS_LABEL = {
    'eeg-linked-metadata':'EEG 目录内可唯一归属到主文件，且起点、采样率和列名字段有效',
    'eeg-name-match-only':'EEG 命名对应，但时间元数据不足',
    'ambiguous':'命名关系不唯一或有冲突',
    'no-eeg-match':'目录或实体规则不能建立 EEG 对应',
}
SHAPE_LABEL = {'continuous':'连续', 'epoched':'等长分段', 'discontinuous':'非等长/中断分段', '?':'未判定'}
CHANNEL_LABEL = {
    'aux-present':'有附加类型的元数据证据，未发现结构化计数冲突',
    'eeg-only-listed':'可解析通道表仅列 EEG 与允许的非生理辅助项，未检出附加生理类型',
    'conflict':'JSON 与通道表计数冲突；保留正向线索，但不计入非冲突证据',
    'indeterminate':'通道表或计数证据不足/含未明类型；不能当作无附加信号',
}
CLASS_LABEL = {
    'continuous-all': '全数连续', 'continuous-some':'有连续，余下未判定',
    'continuous-mixed':'连续与分段均有声明', 'epoched-all':'全数等长分段',
    'discontinuous-all':'全数非等长/中断分段', 'segmented-some':'有分段声明，未归入全等长/全非等长',
    'unresolved':'形态均未判定', 'declared-derivative':'明确声明 derivative',
    'no-primary':'范围内无主文件',
}
DOC_LABEL = {'species-review':'物种','synthetic-review':'模拟/体模','processing-review':'处理','timing-review':'时间关系'}
TIER_LABEL = {
    'same-file-only':'仅同文件有非冲突附加类型证据',
    'separate-linked-only':'仅有独立 physio 的 EEG 时间映射证据',
    'both':'同文件正向证据与独立 physio 映射均有',
    'no-link-established':'这两类证据均未建立（不等于无两类信号）',
}


def load(name):
    with (ROOT / name).open(encoding='utf-8') as f:
        return json.load(f)


def total(rows, field):
    return sum(r.get(field) or 0 for r in rows)


def add(rows, field):
    out = Counter()
    for r in rows:
        out.update(r[field])
    return out


def selected(rows, field, key):
    return sum(bool(r[field].get(key)) for r in rows)


def shape_class(r):
    if r['derivative']:
        return 'declared-derivative'
    n, c = r['main'], r['shapes']
    if not n:
        return 'no-primary'
    if c.get('continuous') == n:
        return 'continuous-all'
    if c.get('continuous'):
        return 'continuous-mixed' if c.get('epoched') or c.get('discontinuous') else 'continuous-some'
    if c.get('epoched') == n:
        return 'epoched-all'
    if c.get('discontinuous') == n:
        return 'discontinuous-all'
    return 'segmented-some' if c.get('epoched') or c.get('discontinuous') else 'unresolved'


def ds_link(r):
    return f"[{r['id']}@{r['tag']}](https://openneuro.org/datasets/{r['id']}/versions/{r['tag']})"

def catalog_group(r):
    tags = set(r['scope_tags'])
    if not tags:
        return '无目录标签'
    extra = tags - {'eeg', 'events', 'electrodes', 'channels'}
    if not extra:
        return 'EEG/描述项'
    return 'EEG+行为项' if extra == {'beh'} else '标有其他信号/影像等'



def text(value):
    return str(value or '—').replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('|','\\|').replace('\n',' ')


def fmt(value):
    return f'{value:,}'


def subcounts(counter, keys):
    return '/'.join(fmt(counter.get(k,0)) for k in keys)


def pct(a,b):
    return f'{a/b:.1%}' if b else '无分母'


def row_table(headers, values):
    cols = ['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join('---' for _ in headers) + ' |']
    cols.extend('| ' + ' | '.join(map(str,r)) + ' |' for r in values)
    return cols


def record_joint_counts(tsv_name):
    # Count records, not arithmetic sums of overlapping channel labels.
    c = Counter()
    sets = {}
    with gzip.open(ROOT / tsv_name, 'rt', encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t'):
            if r['declared_derivative'] or r['shape'] != 'continuous':
                continue
            typ = set(r['additional_types'].split(','))
            for key, target in [('任一 EOG/ECG/EMG', {'EOG','ECG','EMG'}), ('同时 EOG+ECG+EMG', {'EOG','ECG','EMG'})]:
                keep = bool(typ & target) if key.startswith('任一') else target <= typ
                if keep:
                    tier = '有冲突' if r['channel_state'] == 'conflict' else '非冲突'
                    c[(key,tier)] += 1
                    sets.setdefault((key,tier),set()).add(r['id'])
    return c, sets


def render(audit, frozen, sources, proof_name, tsv_name):
    assessed = audit['pairing_assessed']
    rows = audit['datasets']
    raw = [r for r in rows if not r['derivative']]
    n = len(rows)
    rnum = total(rows, 'main')
    sha, sh_raw = add(rows,'shapes'), add(raw,'shapes')
    classes = Counter(map(shape_class, rows))
    cont = selected(raw,'shapes','continuous')
    ca = add(rows,'channels')
    modes = add(rows,'aux_evidence_sources')
    record_cross = add(rows,'pair_record')
    continuous_cross = Counter()
    for r in raw:
        continuous_cross.update(r['pair_by_shape'].get('continuous',{}))
    rmeta = add(rows,'side_coverage')
    phys = Counter(p['state'] for r in rows for p in r['physio'])
    physnorm = {state:sum(any(p['state']==state for p in r['physio']) for r in rows) for state in PHYS_STATES}
    physds = sum(bool(r['physio']) for r in rows)
    linked_ds = physnorm['eeg-linked-metadata']
    linked_records = record_cross['separate-linked-only'] + record_cross['both']
    pure = [r for r in rows if r['eeg_only_metadata_candidate']]
    other_ds = sum(bool(set(r['other_file_counts'])-{'beh'}) for r in rows)
    licenses = Counter(r['license'] or '未填' for r in rows)
    formats = add(rows,'formats')
    d = audit['duplicates']
    miss, leg = audit['metadata_unread'], audit['metadata_legacy_encoding']
    meta_total = sum(audit['metadata_ok'].values())
    expected = Counter(x['kind'] for x in miss) + Counter(audit['metadata_ok'])
    all_subjects = [r['catalog_subjects'] for r in rows if r['catalog_subjects'] is not None]
    mp, mr = add(rows,'metadata_paths'), add(rows,'metadata_paths_read')
    root_checked = [(r,m['fields']) for r in sources['datasets'] for m in r['metadata']
                    if m['path'] == 'dataset_description.json' and 'fields' in m]
    root_diffs = [(r,f.get('License')) for r,f in root_checked if r['catalog_license'] != f.get('License')]
    lines = [
        '# OpenNeuro EEG 完整元数据调研｜MultiBioSignal' if assessed else '# OpenNeuro EEG 阶段调研（配对待核）｜MultiBioSignal', '',
        f"**冻结窗口：** {frozen['started_utc']} 至 {frozen['finished_utc']}（UTC）。分析产物时间：{audit['audited_utc']}。",
        f"**结论：** 固定 **{n} 套公开版本**，目录中有 **{fmt(rnum)} 个 EEG 主文件**" + (
            f"（较阶段版排除 {len(audit.get('hidden_excluded_main', ()))} 个隐藏 AppleDouble 文件 `ds007216` `._*.vhdr`）。" if assessed else "。"
        ) + f"不含明确声明 `derivative` 的版本时，**{cont} 套 / {fmt(sh_raw['continuous'])} 个主文件**有连续声明；不是等量可用原始 EEG。",
        f"按通道表或侧车，在 **{selected(rows,'channels','aux-present')} 套 / {fmt(ca['aux-present'])} 个 EEG 主文件**上找到非冲突附加类型证据；另有 **{fmt(ca['conflict'])} 个主文件**计数冲突，单列。",
        (f"独立 `physio` 文件见于 **{physds} 套**，其中 **{linked_ds} 套 / {fmt(linked_records)} 个 EEG 主文件**（{fmt(phys['eeg-linked-metadata'])} 条独立 `physio` 路径）建立了相对元数据时间映射；**{physnorm['eeg-name-match-only']} 套 / {fmt(phys['eeg-name-match-only'])} 条**仅名称对应（含 `ds008257` 缺 `SamplingFrequency` 及 `ds005540` Unix Epoch 绝对时间戳），**{fmt(phys['ambiguous'])} 条**歧义，**{fmt(phys['no-eeg-match'])} 条**无 EEG 对应。" if assessed else
         f"**配对待核：** 独立 `physio` 文件见于 **{physds} 套**，但未运行逐条跨文件配对和计时判定，不能写成无配对。") + '本轮没有验证任何样本级同步。',
        f"严格口径下，**{len(pure)} 套**满足‘在已检查元数据中只列 EEG（可含触发/参考等）’候选。它不同于 OpenNeuro 标签只写 EEG，也不是纯 EEG 保证。", '',
        f'证据：[逐记录 TSV.GZ]({tsv_name}) · [逐版本 JSON]({proof_name}) · [冻结目录](筛选证据.json) · [初次补扫](补扫证据.json)' + (
            ' · [独立复核报告](独立复核报告.md) · [阶段版交接](复核交接.md)' if assessed else ''
        ) + '。此前带抽样上限的[目录初筛](OpenNeuro_EEG_数据集盘点.md)和[模态分表](OpenNeuro_EEG_模态分表.md)保留作历史对照。', '',
    ]
    if assessed:
        lines += [
            '## 0. 较阶段版（`*_待配对`）的关键修复与口径变更', '',
            *row_table(('修复项','阶段版（历史存档未改）','完整版（本报告）','说明'), [
                ('主文件数（P0-4）', '103,657', fmt(rnum), '排除 `ds007216` 1 个 AppleDouble 隐藏文件 `._*.vhdr`（4,096 B，含配套 `-12,288 B`、`continuous -0.17 h`）'),
                ('跨集重复（P0-1）', '37 套 / 1,086 负载 / 511 单元 / 39 对', f"{d['dataset_count']} 套 / {fmt(d['shared_payload_objects'])} 负载 / {fmt(d['shared_complete_unit_signatures'])} 单元 / {len(d['pairs'])} 对", '补入遗留 `MD5E-` annex 摘要，恢复 `ds002791↔ds003420`(92) 与 `ds002833↔ds003421`(78)'),
                ('其他非 `beh` 模态（P0-2）', '44 套', f'{other_ds} 套', '补全 `eye_tracker/`、`et/`、`pupil/`、`ecg/`、`fnirs/`、`eye/`、`eyetrack/`、`mov/`、`pos/`、`biopac/`、`video/`、`func-complex/`、`ieeg/*.TRC`；`headmodel/` 单列衍生头模型不计第二信号'),
                ('`SoftwareFilters`（P0-3）', '`listed` 9,790 / `none-claimed` 0 / `not-declared` 93,867', f"`listed` {fmt(add(rows,'software_filters')['listed'])} / `none-claimed` {fmt(add(rows,'software_filters')['none-claimed'])} / `not-declared` {fmt(add(rows,'software_filters')['not-declared'])}", '递归识别嵌套 `FilterDescription.Description` 的 `none/n/a/NA` 占位字典与 `{}`，消除 4,850 条假阳性'),
                ('通道口径（P1-5/P1-6）', '`eeg-only-listed` 42,708 / `indeterminate` 23,315', f"`eeg-only-listed` {fmt(ca['eeg-only-listed'])} / `indeterminate` {fmt(ca['indeterminate'])}", '补入 `microV/microvolts/nS/μS`（留 `tsv-unit-noncanonical` 标记）、扩大 EEG 名上生理线索正则（新拦 `ds004502` `EOGN/EOGP`、`ds008859` `EXG09..16`）、补 `GSR/PPGChannelCount`'),
                ('严格纯 EEG 候选', '81 套', f'{len(pure)} 套', '净变化 +12：剔除 3 套含眼动/瞳孔目录（`ds004588/6593/7114`）与 2 套含生理样通道名（`ds004502/8859`），放回 17 套仅因 `microV/microvolts` 写法被误拒且无其他模态的集合'),
                ('`ecg/*_physio.json`（P1-3）', '`not-listed` 36', f"`outside-fetch-allowlist` {fmt(add(rows,'physio_json_coverage')['outside-fetch-allowlist'])}", '`ds007169/7262` 共 36 个 JSON 存在于目录树但不在历史抓取白名单'),
            ]), '',
        ]
    lines += [
        '## 1. 范围、证据和缺口', '',
        f"- 目录：OpenNeuro GraphQL `datasets(modality: EEG)`，各页 {', '.join(str(p['n']) for p in frozen['pages'])}；再以 `snapshot(datasetId,tag)` 列全冻结版本。此处不是实时站点总数，也不推测未标 EEG 的其他库藏。",
        f"- 结构：{n}/{n} 套树；API 非空唯一路径共 {fmt(total(rows,'tree_n'))}。主文件定义为非 `desc-` 的 `sub-*/[ses-*/]eeg/*_eeg.{chr(123)}edf,bdf,vhdr,set{chr(125)}` 目录条目" + ('（排除隐藏 `._*` 文件）' if assessed else '') + "；同 basename 的 BrainVision `.vmrk/.eeg` 和 EEGLAB `.fdt`（若列出）是配套，不另算 EEG 主文件。",
        f"- 文本覆盖：{fmt(meta_total)}/{fmt(meta_total+len(miss))} 个有可读正文；按对象身份去重，不是记录覆盖。正文只读 EEG/physio JSON、通道表、根 README/CHANGES；按冻结对象校验，遗留格式补核另记。未读信号、医学影像、`physio` 波形、`scans.tsv`、事件载荷或衍生信号。",
        f"- 按记录：覆盖 {fmt(rmeta['EEG JSON'])}/{fmt(rnum)} 个匹配且可解析的 EEG JSON 链，{fmt(rmeta['channels.tsv'])}/{fmt(rnum)} 个匹配且读到正文的通道表（读到不等于格式正确）。{sum(bool(r['docs_n']) for r in rows)}/{n} 套读到至少一份根 README/CHANGES。", '',
    ]
    lines += row_table(('元数据文本类别','唯一对象范围','成功对象','目录路径','可对应已读正文路径'),
                       [(k,fmt(expected[k]),fmt(audit['metadata_ok'].get(k,0)),fmt(mp[k]),fmt(mr[k])) for k in sorted(expected)])
    if miss:
        lines += ['', '剩余未读：' + '；'.join(f"`{x['source'][0]}/{x['source'][1]}`（{text(x['error'])}）" for x in miss) + '。`._` 隐藏文件不参与侧车继承。']
    if leg:
        lines += ['', f"有 {len(leg)} 个正文是按对象摘要补回的遗留编码/异常文本：" + '、'.join(f'{text(k)} {v}' for k,v in sorted(Counter(x['encoding'] for x in leg).items())) + '。这不代表原文件符合 UTF-8 或 BIDS；证据 JSON 保留对象、来源及解释方式。']
    lines += ['', '## 2. 连续、分段、未判定：不能和原始程度混为一谈', '']
    lines += row_table(('记录形态','全部主文件','非声明 derivative 主文件','有该形态证据的非声明 derivative 版本†'),
                       [(SHAPE_LABEL[k],fmt(sha[k]),fmt(sh_raw[k]),selected(raw,'shapes',k)) for k in SHAPES])
    lines += ['', '† 同一版本可含多种形态，因此上列版本数不能相加；下列按版本互斥。']
    lines += ['', '；'.join(f'{label} **{classes[k]}**' for k,label in CLASS_LABEL.items()) + '。',
              f"- 未判定记录的原因：" + '；'.join(f'`{k}` {fmt(v)}' for k,v in add(rows,'shape_gaps').most_common()) + '。',
              '- `RecordingType` 指发布数据的记录形态；近处 JSON 覆盖远处键，同层多份可用或形态/`EpochLength` 矛盾留未知。BIDS 根结构、扩展名、`events.tsv`、无滤波声明都不能证明未重参考、未降采样、无伪迹、可打开或可直接训练。', '',
              '## 3. 同文件额外通道：把明确标注、侧车声明、冲突分开', '']
    lines += row_table(('状态','EEG 主文件','至少一条这样的固定版本†'),
                      [(label,fmt(ca[k]),selected(rows,'channels',k)) for k,label in CHANNEL_LABEL.items()])
    lines += ['', f"非冲突附加证据：至少一项通道表类型明确 **{fmt(modes['typed-channel-table'])}**，仅由侧车给正数声明 **{fmt(modes['sidecar-only'])}**。单条记录可能混有不同来源的类型，下面按类型分开，不用单条记录级别代替类型级别。脚本对 TSV 类型、名称、单位、状态及 JSON 通道计数留异常标记；`bad` 不会让一个已列的通道消失。", '']
    if assessed:
        ccat = add(rows, 'channel_conflict_categories')
        lines += [f"- **冲突细分（{fmt(ca['conflict'])} 条）：** 仅 `EEGChannelCount` 与通道表不一致、无附加生理计数冲突的 **{fmt(ccat['eeg-count-only'])} 条**（{pct(ccat['eeg-count-only'], ca['conflict'])}）；涉及 `EOG/ECG/EMG/GSR/PPG` 计数的冲突 **{fmt(ccat['aux-count-involved'])} 条**（{pct(ccat['aux-count-involved'], ca['conflict'])}）。下游筛选附加生理时勿将前者误读为附加生理冲突。",
                  f"- **非规范单位与未解字段：** `microV`/`microvolts` 等非规范微伏拼写及 `nS`/`μS` 已纳为可识别单位并保留 `tsv-unit-noncanonical` 标记（`microV/24` 仍留 `unexpected`）；`ds008837` 等同时存在 `acq-aux_eeg.json`（含 `PPGChannelCount=2`、`EDACHannelCount=1`、50 Hz）与主 `eeg.json`（250 Hz）的同层歧义仍保守留 `same-level-ambiguous`。", '']
    atypes = {code for r in rows for sh in r['aux_type_by_shape'].values() for code in sh}
    pertype = []
    for code in sorted(atypes, key=lambda k:(k not in ('EOG','ECG','EMG'),k)):
        c, cc = Counter(), Counter()
        for r in rows:
            for shape,kinds in r['aux_type_by_shape'].items():
                evidence = kinds.get(code,{})
                c.update(evidence)
                if shape == 'continuous' and not r['derivative']:
                    cc.update(evidence)
        pertype.append((code, *(fmt(c[k]) for k in AUX_MODES), *(fmt(cc[k]) for k in AUX_MODES)))
    lines += row_table(('附加类型','全部：表明确','全部：仅侧车','全部：冲突','连续非派生声明：表明确','连续非派生声明：仅侧车','连续非派生声明：冲突'), pertype)
    jc, jds = record_joint_counts(tsv_name)
    lines += ['', '类型可在一条记录里重叠，不能把上表逐列相加当作记录数。限定“未声明 derivative、标为连续”的记录：']
    for key in ('任一 EOG/ECG/EMG','同时 EOG+ECG+EMG'):
        lines.append(f"- {key}：非冲突 {fmt(jc[key,'非冲突'])} 条 / {len(jds.get((key,'非冲突'),()))} 套；带冲突 {fmt(jc[key,'有冲突'])} 条 / {len(jds.get((key,'有冲突'),()))} 套。仅表示发布记录元数据列出，不证明三路无坏道或样本对齐。")
    lines += ['', '触发、参考和其他已识别非生理项不是额外生理模态；`n/a`、未知类型或缺表不判作纯 EEG。严格数据集候选额外要求所有范围内记录都 `eeg-only-listed`、非声明 derivative、目录和标签未出现未清除的其他信号/影像线索、无另存 physio、无已识别范围外 EEG。', '',
              '## 4. 独立生理文件、其他模态和配对强度', '',
              f"共 {fmt(sum(phys.values()))} 个 `*_physio.tsv[.gz]` 路径，分布在 {physds} 套。`*_stim.tsv[.gz]` 列出 {fmt(total(rows,'stim_table_paths'))} 个，单独记，不算生理记录；普通事件表也不当作生理波形。"]
    if assessed:
        lines += ['', *row_table(('独立 physio 证据','文件路径','有该状态的固定版本†'), [(PHYS_LABEL[s],fmt(phys[s]),physnorm[s]) for s in PHYS_STATES])]
        lines += ['', f"成功合并 physio JSON 的独立路径：{fmt(add(rows,'physio_json_coverage')['valid-json'])}/{fmt(sum(phys.values()))}；另有 {fmt(add(rows,'physio_json_coverage')['outside-fetch-allowlist'])} 个（`ds007169@1.0.5`、`ds007262@1.1.0` 的 `ecg/*_physio.json`）存在于目录树但不在历史抓取白名单，**并非未列出**。时间映射要求同 EEG 数据类型目录内的 BIDS 实体唯一精确对应（剥离 `recording-`）、`StartTime` 为有限且合理的相对偏移（`|StartTime| < 1e8 s`，拒绝未配 EEG 绝对锚点的 Unix Epoch 时间戳）、`SamplingFrequency` 正有限、`Columns` 为非空无重复字符串列表。未从信号验证持续期重叠、时钟漂移和样本偏移；`func/`/`anat/`/`beh/`/`ecg/` 的起点不能拿来对 EEG。", '',
                  '以 EEG 主文件为分母，同文件证据与独立映射按下列互斥组合计数，避免一个 EEG 对多个 physio 时重复计数：', '']
        lines += row_table(('证据组合','全部主文件','连续且非声明 derivative 主文件'), [(TIER_LABEL[k],fmt(record_cross[k]),fmt(continuous_cross[k])) for k in CROSS])
    else:
        lines += ['', f"其中 {fmt(add(rows,'physio_json_coverage')['valid-json'])} 个独立路径能读到匹配且可解析的 physio JSON。**本表只确认路径和 JSON 读取情况，当前跨文件配对和时间映射均未判定**。", '']
    other = add(rows,'other_file_counts')
    lines += ['', f"另有 {other_ds} 套从认可的文件名/扩展名看到非 EEG、非行为的信号或影像文件（各模态可重叠，独立 physio 已单列不并入该数）。"]
    labels = Counter(map(catalog_group,rows))
    lines += ['', '按 OpenNeuro 标签另计：' + '；'.join(f'{k} {v} 套' for k,v in labels.most_common()) + '。这与独立文件、同文件通道和配对证据都不是同一口径。']
    linked_examples = []
    for r in rows:
        good = [p for p in r['physio'] if p['state']=='eeg-linked-metadata']
        if good:
            p=good[0]
            linked_examples.append((ds_link(r),len(good),f"`{p['path']}`",f"`{p['candidates'][0]}`"))
    if linked_examples:
        lines += ['', '有元数据时间映射的版本（每套列第一个路径示例，其他路径和字段见逐版本证据）：', '',
                  *row_table(('版本','独立 physio 通过条目','physio 示例','对应 EEG 主文件'),linked_examples)]
    lines += ['', *row_table(('路径识别模态','固定版本','路径条目'),[(k,selected(rows,'other_file_counts',k),fmt(v)) for k,v in other.most_common()])]
    lines += ['', '同一个 `sub-` 只证明命名属于同一被试标签；另外明确同 `ses-` 才是会话级命名证据；同名 `task-/run-` 也不是共同时间轴。行为记录/问卷和普通事件表不算第二路采样信号。', '',
              '## 5. 来源、版本、许可与重复', '',
              '- 原始程度：以快照 `DatasetType` 声明单列派生版本；其余写“非声明 derivative”，不是“已核验原厂原始数据”。`SoftwareFilters` 的 JSON 字段仅作弱证据，不代替文档或信号。']
    sw = add(rows,'software_filters')
    lines += [f"- `SoftwareFilters`：明确写无的 {fmt(sw['none-claimed'])}、列出内容的 {fmt(sw['listed'])}、未可判出的 {fmt(sw['not-declared'])} 个主文件。",
              '- 标题和可读 README/CHANGES 的关键词只打复核标记。物种、模拟、预处理或同步的否定句、引用他人协议、工具名和实际发布事实必须逐例分开；没命中不等于人类原始数据或未同步。',
              '- 许可读当前冻结快照的 `dataset_description` 结构化 `License` 值，未空填、不从网站政策替单套补值。OpenNeuro 平台公开发布原则与单套说明、引用和第三方复用条件分别看。', '',
              *row_table(('许可原字段（分组）','固定版本数'), [(text(k),v) for k,v in licenses.most_common()]),
              '', f"另核对 [重点版本根文件](来源与许可复核证据.json)：{len(root_checked)}/{len(sources['datasets'])} 套读到固定版 `dataset_description.json`。目录字段与根文件字段不同的 {len(root_diffs)} 套：" + '；'.join(f"`{r['id']}@{r['tag']}` 目录 {text(r['catalog_license'])} → 根文件 {text(v)}" for r,v in root_diffs) + '。总表保留目录原字段，以上是根文件补证，不把 README 条款冲突自动消掉。',
              '- `ds003620@1.1.1` 与 `ds003751@1.0.6`：冻结版 JSON 写 CC0，根 `LICENSE` 标题为 ODbL，README 也指向 ODbL。`ds002721@1.0.3`：根 JSON 写 CC0，README 第 49 行却写 CC BY 4.0。',
              '- `ds005688@1.0.1`：根 JSON 写 CC0，README.txt 第 11–16 行写仅学术非商业等条件；`ds008878@1.0.0`：根 JSON 写 CC0，README.md 第 5 行自述不是授权公开版本。上述都标为来源/条款冲突，不据平台字段假定可无条件复用。',
              *(
                  ['- `ds002720/ds002722/ds002724`（与 `ds002721` 同系列）：冻结目录写 CC0，README 分别第 44/54/51 行写 Reading 大学 CC BY 4.0。`ds005385`（3,264 主文件）：目录写 CC0，README.md 第 5–7 行勾选 Data user agreement 并注明 **36 个月宽限期**后才按 CC0 公开。',
                   '- 已入 [来源与许可复核证据.json](来源与许可复核证据.json) 亦须正文显式披露：`ds005620@1.0.0`（目录 CC0，README.txt 第 19 行 CC-BY-4.0）、`ds006850@1.0.0`（目录 CC0，README 第 7 行 CC BY 4.0）、`ds005946@1.0.1`（`derivative`，目录 CC0，README 第 7–9 行写 IUSS Pavia 专有且仅限学术非商用 `CC-BY-NC-SA`）。HBN-EEG（`ds005505`–`ds005516`）Releases 1–11 为 `CC BY SA 4.0`，其 README 第 84 行另提及未托管于 OpenNeuro/NEMAR 的 `Release NC` 为非商用 `CC-BY-NC-SA-4.0`。',
                   '- 跨库去重提醒：`ds004362@1.0.1`（1,526 条主文件）README 第 4 行明文标注来源为 PhysioNet `eegmmidb/1.0.0/`，与非 OpenNeuro EEG 汇总时禁止双计。']
                  if assessed else []
              ),
              '- 还区分数据、代码和刺激材料的条款。版本字段、作者文档及许可证存在冲突时，此表只记录证据，不作法律裁决。',
              '', f"重复：在非声明 derivative 的版本中，**{d['dataset_count']} 套**参与跨版本 ID 的对象重复；**{fmt(d['shared_payload_objects'])} 个**负载对象摘要、**{fmt(d['shared_complete_unit_signatures'])} 个**列全配套的单元摘要跨数据集相同，共 {len(d['pairs'])} 对数据集" + (
                  f"（含遗留 `MD5E-` annex 对象标识，非抗碰撞密码学声明）。另检测到 **{d['intra_dataset']['dataset_count']} 套**数据集内部存在 **{d['intra_dataset']['duplicate_groups']} 组**完全相同的负载对象（{d['intra_dataset']['extra_files']} 个多余主文件）。"
                  if assessed and 'intra_dataset' in d else "。"
              ) + "摘要来自目录对象，不是重下载的波形比对；不同摘要也不排除同一数据重编码、预处理或人群重叠。", '',
              *row_table(('版本 A','版本 B','共享负载对象数','共享完整列举单元摘要数'),
                         [(ds_link(next(r for r in rows if r['id']==p['id1'])),ds_link(next(r for r in rows if r['id']==p['id2'])),p['payload_objects'],p['complete_listed_units']) for p in (d['pairs'] if assessed else d['pairs'][:20])]),
              '', '## 6. 规模口径', '',
              f"- 目录索引被试数合计 **{fmt(sum(all_subjects))}**（{len(all_subjects)}/{n} 套有值）；从主文件 `sub-` 反推的 **{fmt(total(rows,'subjects'))}** 是各固定版本内部去重后相加。都不是跨数据集去重后的独立人数，也不等于参与全部模态的人数。",
              f"- 显式 `(sub-, ses-)` 在各套内去重后合计 **{fmt(total(rows,'explicit_subject_sessions'))}**；含 `run-` 实体的 EEG 主文件 **{fmt(total(rows,'paths_with_run_entity'))}** 个。都不是实测会话/实验次数。",
              f"- 主文件格式：" + '；'.join(f'`.{ext}` {fmt(v)}' for ext,v in formats.most_common()) + '。',
              f"- `RecordingDuration` 正数时长：非声明 derivative 的连续记录中 {fmt(total(rows,'continuous_duration_n'))}/{fmt(sh_raw['continuous'])} 有值（{pct(total(rows,'continuous_duration_n'),sh_raw['continuous'])}）；声明合计 **{total(rows,'continuous_declared_s')/3600:,.1f} 小时**。对缺失不补值；没有验证中断、丢包、有效时长、病理标签或质量。",
              f"- 目录文件大小可加总的主记录 {fmt(total(rows,'known_record_files_size_n'))}/{fmt(rnum)}，主文件加同名已列配套合计 **{fmt(total(rows,'known_record_files_bytes'))} B**（{total(rows,'known_record_files_bytes')/10**12:.3f} TB，十进制）。不是整个快照容量、去重体积或下载/解包空间。BrainVision 缺同名配套的 {fmt(add(rows,'structural_flags')['brainvision-companion-not-listed'])} 条，未读 `.vhdr`/`.set` 验正文指针或可加载性。",
              f"- 非标准格式范围内 EEG 条目 **{fmt(total(rows,'nonstandard_eeg'))}**，在规定主路径以外的标准格式 EEG 条目 **{fmt(total(rows,'paths_outside_raw'))}**，单列且未并入主文件形态/时长。", '',
              '## 7. 关键样例与边界', '',
              '- `ds003458@1.1.0`：目录标签不能排除附加生理。侧车写 EOG/ECG/EMG，通道表类型/单位不足，说明文件又提醒 EKG 标签可能对应肌电；不按已确认三路生理采集计。',
              '- `ds003768@1.0.13`：作者文档描述同时 EEG/fMRI，提及 EOG/ECG；采集描述 5000 Hz 和发布 EEG 侧车 250 Hz 分属不同证据。没有任务级样本同步或同步残差实测。',
              ('- `ds005540`：94 个 `eeg/*_physio.json` 的 `StartTime` 全部为 2023–2024 年 Unix Epoch 绝对秒数（1,692,357,967–1,721,627,846），而 EEG JSON 无对应绝对时间锚点；故 20 条唯一实体匹配保守降级为 `eeg-name-match-only`（非有效相对时间映射），72 条匹配 `run-01`/`run-02` 标 `ambiguous`，2 条（`sub-01` 无 EEG）标 `no-eeg-match`。'
               if assessed else '- `ds005540`：GSR/PPG 的独立文件名可以提示配对；缺少完整 EEG 相对时间元数据时，不从文件名推共同采样时间轴。'),
              *(
                  ['- `ds005873@1.1.0`（SeizeIT2）：除 EEG 外独立目录含 `ecg`（2,804）、`emg`（2,804）、`motion`/`mov`（2,551）；124 个共有 `sub-/ses-` 与 2,804 个同名 `run-` 仍仅作命名级证据，未验样本级同步。`ds003838@1.0.6` 另含 `ecg`（166 `.set`）与 `eyetrack`/`pupil`（84 `.tsv`）；`ds004022@1.0.0` 另含 `fnirs`（21 `.mat`）；`ds007554@1.0.0` 另含 `nirs`（519）与 `beh/` 下 `ECG/EMG/biodex/pushbutton`（781 `physio`）；`ds008892@1.0.0` 的 `nirs`（10）与 EEG 零共有被试。`ds007353@1.1.1` 为 `ses-eeg` vs `ses-meg`（27 共有被试、0 共有会话）。']
                  if assessed else []
              ),
              '- `ds007181@1.0.1`：T1w 与 EEG/PSG 同套、部分同被试；任务和采集关系仍需证据，不算同步。', '',
              '- `ds004514@1.1.2` README 第 2 行：作者明确称 12 名参与者 EEG 与 fNIRS 同时记录。`ds006945@1.2.1` README.md 第 5 行：MRI 在 9 次 EEG 相关实验之后进行。两者都可能有相同被试标签，只有前者有共同采集的作者声明。',
              '- `ds005688@1.0.1` README.txt 第 29、32 行是小鼠 ECoG；`ds006366@1.0.1` README.md 第 26 行记 128 Hz 降采样和 4 秒分段；`ds004784@1.0.4` README 第 1–5 行是导电头部体模。相反，`ds006921@1.1.1` README.md 第 1、3 行的 `phantom` 指幻肢痛患者，不是体模。',
              '- `ds005982@1.0.0` README 第 4 行记同时 EEG-fMRI 且去过脉冲伪迹；不能把根目录看起来是 BIDS raw 当未处理的证据。',
              '判据来源：[BIDS EEG](https://bids-specification.readthedocs.io/en/stable/modality-specific-files/electroencephalography.html) · [BIDS 生理记录](https://bids-specification.readthedocs.io/en/stable/modality-specific-files/physiological-recordings.html) · [BIDS 继承](https://bids-specification.readthedocs.io/en/stable/common-principles.html#the-inheritance-principle) · [OpenNeuro 版本与发布说明](https://docs.openneuro.org/user_guide.html)。', '',
              f'## 8. 全部 {n} 套固定版本', '',
              '`C/E/D/?` 为连续/等长段/非等长段/未判定主文件数；`表/侧/冲/仅/未知` 为有类型表证据/仅有侧车附加证据/冲突/仅列 EEG 状态/未判定。其他列为认可的非 EEG 文件路径方向，`beh` 不是生理波形。文档标签是复核入口，不是筛除判决。',
              ('`时/名/歧/无` 为有时间映射/仅名称对应/歧义/无 EEG 对应的独立 physio 文件数，不是对应 EEG 条数。' if assessed else '`physio 路径` 是文件路径数，配对尚未判定。'), '',
    ]
    byrow = []
    for r in rows:
        c = r['channels']; modes = r['aux_evidence_sources']
        ch = subcounts(modes,AUX_MODES) + '/' + subcounts(c,('eeg-only-listed','indeterminate'))
        p = subcounts(Counter(x['state'] for x in r['physio']),PHYS_STATES) if assessed else fmt(len(r['physio']))
        other_text = ', '.join(sorted(r['other_file_counts'])) or '—'
        if r['eeg_only_metadata_candidate']:
            other_text += ' · 仅 EEG 元数据候选'
        doc_text = '/'.join(DOC_LABEL[f] for f in r['document_flags']) or '—'
        byrow.append((ds_link(r),text(r['name']),fmt(r['subjects']),fmt(r['main']),CLASS_LABEL[shape_class(r)],
                      subcounts(r['shapes'],SHAPES),ch,p,other_text,doc_text,text(r['license'])))
    phys_header = '时/名/歧/无' if assessed else 'physio 路径'
    lines += row_table(('固定快照','名称','EEG 路径被试','EEG主文件','互斥版本分组','C/E/D/?','表/侧/冲/仅/未知',phys_header,'其他文件方向','文档复核','目录许可'),byrow)
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--check',action='store_true',help='verify the saved Markdown equals fresh rendering')
    ap.add_argument('--record-metadata-only',action='store_true',help='render interim data with unassessed pairing')
    args = ap.parse_args()
    partial = args.record_metadata_only
    target = ROOT / ('OpenNeuro_EEG_阶段调研_待配对.md' if partial else 'OpenNeuro_EEG_完整调研.md')
    proof_name = '阶段调研证据_待配对.json' if partial else '完整调研证据.json'
    tsv_name = ('OpenNeuro_EEG_逐记录证据_待配对.tsv.gz' if partial else 'OpenNeuro_EEG_逐记录证据.tsv.gz')
    audit = load(proof_name)
    if audit['pairing_assessed'] is not (not partial):
        raise ValueError('report mode does not match pairing assessment')
    document = render(audit,load('筛选证据.json'),load('来源与许可复核证据.json'),proof_name,tsv_name)
    if args.check:
        if target.read_text(encoding='utf-8') != document:
            raise ValueError('Markdown differs from evidence rendering')
        print('Report matches evidence rendering')
    else:
        with target.open('x',encoding='utf-8',newline='\n') as f:
            f.write(document)
        print(target)


if __name__ == '__main__':
    main()
