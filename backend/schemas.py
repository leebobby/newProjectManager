from datetime import date, datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

import enums
# 审计时间戳（created_at / updated_at / uploaded_at）用 LocalDT：库里存 UTC，
# 出接口转成带 +08:00 的 ISO。用户手填的日期列（planned_date / range_* /
# release_date / planned_close_date …）保持 datetime——那些本来就是本地时间，
# 转换会凭空加 8 小时。详见 timeutil.py 顶部说明。
from timeutil import LocalDT
from license_algorithms import algorithm_values


# Pydantic v2 把 model_ 视为受保护命名空间，CustomerStatus 里有个 `model` 列，
# 这里全局放开，避免警告/冲突。
_BASE_CONFIG = ConfigDict(from_attributes=True, protected_namespaces=())


# ===== Customer (主数据) =====
class CustomerAliasOut(BaseModel):
    id: int
    alias: str

    model_config = ConfigDict(from_attributes=True)


class CustomerBase(BaseModel):
    code: str
    display_name: Optional[str] = ""
    region: Optional[str] = ""
    industry: Optional[str] = ""
    intro: Optional[str] = ""
    key_focus: Optional[str] = ""
    remark: Optional[str] = ""
    is_active: Optional[bool] = True
    sort_order: Optional[int] = 0


class CustomerCreate(CustomerBase):
    aliases: List[str] = []


class CustomerUpdate(BaseModel):
    """单字段或多字段更新；提供 aliases 则做全量替换，未提供则别名不变。"""
    version: int
    code: Optional[str] = None
    display_name: Optional[str] = None
    region: Optional[str] = None
    industry: Optional[str] = None
    intro: Optional[str] = None
    key_focus: Optional[str] = None
    remark: Optional[str] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    aliases: Optional[List[str]] = None


class CustomerOut(CustomerBase):
    id: int
    version: int
    aliases: List[CustomerAliasOut] = []
    created_at: LocalDT
    updated_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


# ===== CustomerStatus =====
class CustomerStatusBase(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    machine_id: str
    battlefield: str
    model: Optional[str] = ""
    current_stage: str
    field_version: Optional[str] = ""
    network_status: Literal["待确认", "在网", "厂内", "已退网"] = "待确认"
    is_shipped: Optional[bool] = None
    attention_level: Optional[int] = 0
    customer_status: str
    recent_focus: Optional[str] = ""
    key_issues: Optional[str] = ""
    issue_url: Optional[str] = ""
    milestones_json: Optional[str] = ""


class CustomerStatusCreate(CustomerStatusBase):
    pass


class CustomerStatusUpdate(BaseModel):
    """编辑允许的字段；机台编号/客户创建后锁定，型号仅管理员可改。
    管理员字段：model / current_stage / field_version / attention_level / issue_url
    所有用户：customer_status / recent_focus / key_issues
    路由层按角色再做校验。
    """
    model_config = ConfigDict(protected_namespaces=())

    version: int
    model: Optional[str] = None
    current_stage: Optional[str] = None
    field_version: Optional[str] = None
    network_status: Optional[Literal["待确认", "在网", "厂内", "已退网"]] = None
    is_shipped: Optional[bool] = None
    attention_level: Optional[int] = None
    issue_url: Optional[str] = None
    customer_status: Optional[str] = None
    recent_focus: Optional[str] = None
    key_issues: Optional[str] = None
    milestones_json: Optional[str] = None


class CustomerStatusOut(CustomerStatusBase):
    id: int
    field_release_version_id: Optional[int] = None
    customer_id: Optional[int] = None
    version: int
    updated_at: LocalDT

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


# ===== CustomerIssue（软件类问题 / 现场关键事务）=====
class CustomerIssueBase(BaseModel):
    """注意：不在 Base 上挂 norm_* 校验器。

    Base 被 Out 继承，而 Out 走 from_attributes 读库；老库里若有历史脏值，
    读取时就会 422。校验只放在 Create/Update（写入口）上。
    """
    kind: Optional[str] = "issue"
    description: Optional[str] = ""
    issue_ref: Optional[str] = ""
    merge_major_version_id: Optional[int] = None
    merge_release_version_id: Optional[int] = None
    urgency: Optional[str] = "一般"
    owner_user_id: Optional[int] = None
    owner_name: Optional[str] = ""
    group_id: Optional[int] = None
    owner_group: Optional[str] = ""
    progress_note: Optional[str] = ""
    category: Optional[str] = ""
    raised_at: Optional[str] = ""
    due_date: Optional[str] = ""
    closed_at: Optional[str] = ""
    status: Optional[str] = "OPEN"
    sort_order: Optional[int] = 0


class CustomerIssueCreate(CustomerIssueBase):
    machine_status_id: int

    @field_validator("kind")
    @classmethod
    def _v_kind(cls, v):
        return enums.norm_issue_kind(v)

    @field_validator("status")
    @classmethod
    def _v_status(cls, v):
        return enums.norm_issue_status(v)

    @field_validator("urgency")
    @classmethod
    def _v_urgency(cls, v):
        return enums.norm_issue_urgency(v)


class CustomerIssueUpdate(BaseModel):
    merge_major_version_id: Optional[int] = None
    merge_release_version_id: Optional[int] = None
    version: int
    description: Optional[str] = None
    issue_ref: Optional[str] = None
    urgency: Optional[str] = None
    owner_user_id: Optional[int] = None
    owner_name: Optional[str] = None
    group_id: Optional[int] = None
    owner_group: Optional[str] = None
    progress_note: Optional[str] = None
    category: Optional[str] = None
    raised_at: Optional[str] = None
    due_date: Optional[str] = None
    closed_at: Optional[str] = None
    status: Optional[str] = None
    sort_order: Optional[int] = None

    @field_validator("status")
    @classmethod
    def _v_status(cls, v):
        return enums.norm_issue_status(v, partial=True)

    @field_validator("urgency")
    @classmethod
    def _v_urgency(cls, v):
        return enums.norm_issue_urgency(v, partial=True)


class CustomerIssueOut(CustomerIssueBase):
    merge_major_version: str = ""
    merge_version: str = ""
    id: int
    machine_status_id: int
    customer_id: Optional[int] = None
    version: int
    updated_at: Optional[LocalDT] = None
    # 汇总页展示用的冗余字段，由路由层填充（非 ORM 列）
    machine_id: Optional[str] = ""
    battlefield: Optional[str] = ""
    owner_display: Optional[str] = ""
    group_name: Optional[str] = ""
    overdue: Optional[bool] = False

    model_config = _BASE_CONFIG


# ===== 硬件问题清零 =====
class HardwareIssueBase(BaseModel):
    source: Optional[str] = ""
    issue_ref: Optional[str] = ""
    summary: Optional[str] = ""
    replaced_part: Optional[str] = ""
    issue_source: Optional[str] = ""
    group_id: Optional[int] = None
    owner_group: Optional[str] = ""
    owner_user_id: Optional[int] = None
    owner_name: Optional[str] = ""
    ccb_conclusion: Optional[str] = ""
    ship_clear_from: Optional[str] = ""
    clear_progress: Optional[str] = ""
    sop_status: Optional[str] = ""
    sort_order: Optional[int] = 0
    # {machine_status_id(str): 清零状态}；后端与 machine_cells_json 互转
    machine_cells: Dict[str, str] = {}
    # 自定义列取值 {列key: 值}；列定义在 config.hw_extra_columns
    extra_fields: Dict[str, str] = {}


class HardwareIssueCreate(HardwareIssueBase):
    pass


class HardwareIssueUpdate(BaseModel):
    version: int
    source: Optional[str] = None
    issue_ref: Optional[str] = None
    summary: Optional[str] = None
    replaced_part: Optional[str] = None
    issue_source: Optional[str] = None
    group_id: Optional[int] = None
    owner_group: Optional[str] = None
    owner_user_id: Optional[int] = None
    owner_name: Optional[str] = None
    ccb_conclusion: Optional[str] = None
    ship_clear_from: Optional[str] = None
    clear_progress: Optional[str] = None
    sop_status: Optional[str] = None
    sort_order: Optional[int] = None
    machine_cells: Optional[Dict[str, str]] = None
    extra_fields: Optional[Dict[str, str]] = None


class HardwareIssueOut(HardwareIssueBase):
    id: int
    version: int
    updated_at: Optional[LocalDT] = None
    owner_display: Optional[str] = ""
    group_name: Optional[str] = ""

    model_config = _BASE_CONFIG


# ===== 关键特性目录（交付状态点灯 + 需求度量 + 责任人 + 附件）=====
class KeyFeatureBase(BaseModel):
    name: Optional[str] = ""
    status: Optional[str] = "分析"
    total_sr: Optional[int] = 0
    accepted_sr: Optional[int] = 0
    to_test_sr: Optional[int] = 0
    fo: Optional[str] = ""
    se: Optional[str] = ""
    intro: Optional[str] = ""
    issue_feature: Optional[str] = ""
    sort_order: Optional[int] = 0


class KeyFeatureCreate(KeyFeatureBase):
    @field_validator("status")
    @classmethod
    def _v_status(cls, v):
        return enums.norm_key_feature_status(v)


class KeyFeatureUpdate(BaseModel):
    version: int
    name: Optional[str] = None
    status: Optional[str] = None
    total_sr: Optional[int] = None
    accepted_sr: Optional[int] = None
    to_test_sr: Optional[int] = None
    fo: Optional[str] = None
    se: Optional[str] = None
    intro: Optional[str] = None
    issue_feature: Optional[str] = None
    sort_order: Optional[int] = None

    @field_validator("status")
    @classmethod
    def _v_status(cls, v):
        return enums.norm_key_feature_status(v, partial=True)


class KeyFeatureOut(KeyFeatureBase):
    id: int
    version: int
    updated_at: Optional[LocalDT] = None
    attachments: List[dict] = []          # 由路由解析 attachments_json
    machine_ids: List[int] = []           # 引用该特性的机台（路由批量填充）

    model_config = _BASE_CONFIG


class MachineFeatureSet(BaseModel):
    feature_ids: List[int] = []


# ===== 客户详情：机台 + SOW + License =====
class CustomerMachineOut(BaseModel):
    """客户详情页机台 tab 用：从 customer_status 派生，含编辑当前进展所需字段。"""
    id: int
    machine_id: str
    model: Optional[str] = ""
    current_stage: Optional[str] = ""
    customer_status: Optional[str] = ""
    field_version: Optional[str] = ""
    network_status: str = "待确认"
    is_shipped: Optional[bool] = None
    field_release_version_id: Optional[int] = None
    attention_level: Optional[int] = 0
    milestones_json: Optional[str] = ""
    version: int

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class SowFieldDefBase(BaseModel):
    key: str
    label: str
    field_type: str = "text"  # text / date / select
    options: Optional[List[str]] = []
    required: Optional[bool] = False
    sort_order: Optional[int] = 0
    is_active: Optional[bool] = True


class SowFieldDefCreate(SowFieldDefBase):
    pass


class SowFieldDefUpdate(BaseModel):
    label: Optional[str] = None
    field_type: Optional[str] = None
    options: Optional[List[str]] = None
    required: Optional[bool] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class SowFieldDefOut(SowFieldDefBase):
    """options 是 JSON Text 列；返回前由 router 显式解码成 list。"""
    id: int


class SowRowBase(BaseModel):
    data: dict = {}
    sort_order: Optional[int] = 0


class SowRowCreate(SowRowBase):
    pass


class SowRowUpdate(BaseModel):
    version: int
    data: Optional[dict] = None
    sort_order: Optional[int] = None


class SowRowOut(SowRowBase):
    """data 是 JSON Text 列；返回前由 router 显式解码成 dict。"""
    id: int
    machine_status_id: int
    version: int
    created_at: LocalDT
    updated_at: LocalDT


class MachineLicenseOut(BaseModel):
    id: int
    machine_status_id: int
    file_name: str
    file_size: int = 0
    remark: Optional[str] = ""
    uploaded_by: Optional[str] = ""
    uploaded_at: LocalDT
    created_at: LocalDT
    model: str = ""
    machine_version: int = 0
    tool_id: str = ""
    uuid: str = ""
    throughput_package: str = ""
    algorithm: List[str] = Field(default_factory=list)
    optional_features: List[str] = []
    version: int = 0
    file_version: int = 0

    model_config = ConfigDict(from_attributes=True)


class MachineLicenseWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_id: str = Field("", max_length=256)
    uuid: str = Field("", max_length=256)
    throughput_package: str = Field("", max_length=128)
    algorithm: List[str] = Field(default_factory=list, max_length=100)
    optional_features: List[str] = Field(default_factory=list, max_length=100)
    remark: str = Field("", max_length=10000)

    @field_validator('algorithm', mode='before')
    @classmethod
    def normalize_algorithm(cls, value):
        return algorithm_values(value)


class MachineLicenseUpdate(MachineLicenseWrite):
    version: int = Field(ge=0)


class MachineLicenseFileOut(BaseModel):
    id: int
    file_version: int
    file_name: str
    file_size: int
    note: str = ""
    uploaded_by: str = ""
    uploaded_at: LocalDT
    snapshot: dict


# ===== 客户自定义信息块（如 MPH状态）=====
class CustomerExtraFieldBase(BaseModel):
    key: str
    label: str
    sort_order: Optional[int] = 0
    is_active: Optional[bool] = True


class CustomerExtraFieldCreate(CustomerExtraFieldBase):
    pass


class CustomerExtraFieldUpdate(BaseModel):
    label: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class CustomerExtraFieldOut(CustomerExtraFieldBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class CustomerExtraValueOut(BaseModel):
    id: int
    machine_status_id: int
    field_id: int
    text: Optional[str] = ""
    file_name: Optional[str] = ""
    file_size: int = 0
    has_file: bool = False
    version: int

    model_config = ConfigDict(from_attributes=True)


class CustomerExtraValueUpdate(BaseModel):
    version: int
    text: Optional[str] = None


# ===== 客户定制化需求 =====
class CustomerCustomReqBase(BaseModel):
    seq: Optional[int] = 0
    description: Optional[str] = ""
    customer_value: Optional[str] = ""
    domain: Optional[str] = ""
    designer: Optional[str] = ""
    involves_other: Optional[str] = ""
    planned_version: Optional[str] = ""
    remark: Optional[str] = ""


class CustomerCustomReqCreate(CustomerCustomReqBase):
    customer_id: int


class CustomerCustomReqUpdate(BaseModel):
    version: int
    seq: Optional[int] = None
    description: Optional[str] = None
    customer_value: Optional[str] = None
    domain: Optional[str] = None
    designer: Optional[str] = None
    involves_other: Optional[str] = None
    planned_version: Optional[str] = None
    remark: Optional[str] = None


class CustomerCustomReqOut(CustomerCustomReqBase):
    id: int
    customer_id: int
    version: int

    model_config = ConfigDict(from_attributes=True)


# ===== Version =====
class VersionBase(BaseModel):
    version_no: str
    title: str
    description: Optional[str] = ""
    release_url: Optional[str] = ""
    released_at: Optional[datetime] = None


class VersionCreate(VersionBase):
    pass


class VersionUpdate(VersionBase):
    pass


class VersionOut(VersionBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


# ===== Iteration (legacy) =====
class IterationBase(BaseModel):
    name: str
    goal: Optional[str] = ""
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    status: Optional[str] = "planning"
    owner: Optional[str] = ""


class IterationCreate(IterationBase):
    pass


class IterationUpdate(IterationBase):
    pass


class IterationOut(IterationBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


# ===== AnnualIteration =====
class AnnualIterationBase(BaseModel):
    year: int
    month: int
    name: Optional[str] = ""
    owner: Optional[str] = ""
    status: Optional[str] = "planning"
    goal: Optional[str] = ""


class AnnualIterationCreate(AnnualIterationBase):
    pass


class AnnualIterationUpdate(BaseModel):
    name: Optional[str] = None
    owner: Optional[str] = None
    status: Optional[str] = None
    goal: Optional[str] = None


class AnnualIterationOut(AnnualIterationBase):
    id: int
    updated_at: Optional[LocalDT] = None

    model_config = ConfigDict(from_attributes=True)


# ===== IterationRequirement =====
class IterationRequirementBase(BaseModel):
    ar_no: Optional[str] = Field(default=None, max_length=64)
    project_id: Optional[int] = None
    seq: Optional[int] = 0
    req_no: Optional[str] = ""
    req_url: Optional[str] = ""
    title: Optional[str] = ""
    owner: Optional[str] = ""
    owner_user_id: Optional[int] = None
    owner_group: Optional[str] = ""
    group_id: Optional[int] = None
    priority: Optional[str] = "P2"
    planned_version: Optional[str] = ""
    target_version_id: Optional[int] = None
    progress_walkthrough: Optional[str] = "未开始"
    progress_reverse: Optional[str] = "未开始"
    progress_stc: Optional[str] = "未开始"
    progress_coding: Optional[str] = "未开始"
    progress_bbit: Optional[str] = "未开始"
    progress_clarify: Optional[str] = "未开始"
    merge_links: Optional[str] = ""
    code_volume: Optional[int] = None
    self_test_case_count: Optional[int] = None
    post_test_issue_count: Optional[int] = None
    remark: Optional[str] = ""


_IR_PROGRESS = ("progress_walkthrough", "progress_reverse", "progress_stc",
                "progress_coding", "progress_bbit", "progress_clarify")


class IterationRequirementCreate(IterationRequirementBase):
    iteration_id: int

    @field_validator("priority")
    @classmethod
    def _v_priority(cls, v):
        return enums.norm_priority(v, partial=False)

    @field_validator(*_IR_PROGRESS)
    @classmethod
    def _v_progress(cls, v):
        return enums.norm_progress(v, partial=False)


class IterationRequirementUpdate(BaseModel):
    ar_no: Optional[str] = Field(default=None, max_length=64)
    version: int
    project_id: Optional[int] = None
    seq: Optional[int] = None
    req_no: Optional[str] = None
    req_url: Optional[str] = None
    title: Optional[str] = None
    owner: Optional[str] = None
    owner_user_id: Optional[int] = None
    owner_group: Optional[str] = None
    group_id: Optional[int] = None
    priority: Optional[str] = None
    planned_version: Optional[str] = None
    target_version_id: Optional[int] = None
    progress_walkthrough: Optional[str] = None
    progress_reverse: Optional[str] = None
    progress_stc: Optional[str] = None
    progress_coding: Optional[str] = None
    progress_bbit: Optional[str] = None
    progress_clarify: Optional[str] = None
    merge_links: Optional[str] = None
    code_volume: Optional[int] = None
    self_test_case_count: Optional[int] = None
    post_test_issue_count: Optional[int] = None
    remark: Optional[str] = None

    @field_validator("priority")
    @classmethod
    def _v_priority(cls, v):
        return enums.norm_priority(v, partial=True)

    @field_validator(*_IR_PROGRESS)
    @classmethod
    def _v_progress(cls, v):
        return enums.norm_progress(v, partial=True)


class IterationRequirementOut(IterationRequirementBase):
    id: int
    iteration_id: int
    project_name: Optional[str] = None    # 由后端解析回填
    version: int

    model_config = ConfigDict(from_attributes=True)


# ===== IterationProductRequirement =====
class IterationProductRequirementBase(BaseModel):
    project_id: Optional[int] = None
    seq: Optional[int] = 0
    req_no: Optional[str] = ""
    req_url: Optional[str] = ""
    title: Optional[str] = ""
    planned_version: Optional[str] = ""
    target_version_id: Optional[int] = None
    priority: Optional[str] = "P2"
    feature: Optional[str] = ""
    feature_fo: Optional[str] = ""
    feature_fo_user_id: Optional[int] = None
    feature_se: Optional[str] = ""
    feature_se_user_id: Optional[int] = None
    feature_tfo: Optional[str] = ""
    feature_tfo_user_id: Optional[int] = None
    code_areas: Optional[str] = ""
    progress_walkthrough: Optional[str] = "未开始"
    progress_reverse: Optional[str] = "未开始"
    progress_domain: Optional[str] = "未开始"
    progress_coding: Optional[str] = "未开始"
    progress_joint_debug: Optional[str] = "未开始"
    progress_clarify: Optional[str] = "未开始"
    progress_test_result: Optional[str] = "未开始"
    estimated_loc: Optional[str] = ""
    actual_loc: Optional[str] = ""
    actual_effort: Optional[str] = ""
    key_risks: Optional[str] = ""


_IPR_PROGRESS = ("progress_walkthrough", "progress_reverse", "progress_domain",
                 "progress_coding", "progress_joint_debug", "progress_clarify",
                 "progress_test_result")


class IterationProductRequirementCreate(IterationProductRequirementBase):
    iteration_id: int

    @field_validator("priority")
    @classmethod
    def _v_priority(cls, v):
        return enums.norm_priority(v, partial=False)

    @field_validator(*_IPR_PROGRESS)
    @classmethod
    def _v_progress(cls, v):
        return enums.norm_progress(v, partial=False)


class IterationProductRequirementUpdate(BaseModel):
    version: int
    project_id: Optional[int] = None
    seq: Optional[int] = None
    req_no: Optional[str] = None
    req_url: Optional[str] = None
    title: Optional[str] = None
    planned_version: Optional[str] = None
    target_version_id: Optional[int] = None
    priority: Optional[str] = None
    feature: Optional[str] = None
    feature_fo: Optional[str] = None
    feature_fo_user_id: Optional[int] = None
    feature_se: Optional[str] = None
    feature_se_user_id: Optional[int] = None
    feature_tfo: Optional[str] = None
    feature_tfo_user_id: Optional[int] = None
    code_areas: Optional[str] = None
    progress_walkthrough: Optional[str] = None
    progress_reverse: Optional[str] = None
    progress_domain: Optional[str] = None
    progress_coding: Optional[str] = None
    progress_joint_debug: Optional[str] = None
    progress_clarify: Optional[str] = None
    progress_test_result: Optional[str] = None
    estimated_loc: Optional[str] = None
    actual_loc: Optional[str] = None
    actual_effort: Optional[str] = None
    key_risks: Optional[str] = None

    @field_validator("priority")
    @classmethod
    def _v_priority(cls, v):
        return enums.norm_priority(v, partial=True)

    @field_validator(*_IPR_PROGRESS)
    @classmethod
    def _v_progress(cls, v):
        return enums.norm_progress(v, partial=True)


class IterationProductRequirementOut(IterationProductRequirementBase):
    id: int
    iteration_id: int
    project_name: Optional[str] = None    # 由后端解析回填
    version: int

    model_config = ConfigDict(from_attributes=True)


# ===== 需求：批量改版本 / 批量挪迭代 · 版本交付范围 =====
class ReqBulkItem(BaseModel):
    """批量操作里的一条：**必须带自己的 version**，批量也走乐观锁。"""
    id: int
    version: int


class ReqBulkUpdate(BaseModel):
    items: List[ReqBulkItem]
    planned_version: Optional[str] = None
    target_version_id: Optional[int] = None
    #: 往后挪几个月（1＝下个月）。与版本字段**互斥**，一次只干一件事
    shift_months: Optional[int] = None


class ReqBulkResult(BaseModel):
    updated: int
    #: 改不动的逐条报出来（乐观锁撞了 / 目标迭代里已有同一条）。
    #: 只报总数的话，人不知道该去改哪几条
    conflicts: List[dict] = []
    #: 挪到了哪几个迭代（如 ["2026-10"]），页面据此提示"去那边看看"
    moved_to: List[str] = []


class IterationRequirementScopeOut(BaseModel):
    """某个迭代版本的**交付范围**（领域需求）。"""
    items: List[IterationRequirementOut]
    #: 因「已变更」被剔除的条数。只剔不报的表现是"这个版本怎么少了两条"
    changed: int = 0


class IterationProductRequirementScopeOut(BaseModel):
    items: List[IterationProductRequirementOut]
    changed: int = 0


# ===== 产品需求 ↔ 领域需求 关联 =====
class ReqLinkSide(BaseModel):
    """关联里"对面那一条需求"的展示快照。

    两侧共用一个形状（列名一样、含义一样），产品需求侧的 owner / owner_group 恒为空
    ——那两列只有领域需求有。各写一份的话，同一批字段会在两个 Tab 里长出两套列名。
    """
    ar_no: Optional[str] = None
    id: int
    seq: Optional[int] = None
    req_no: str = ""
    req_url: str = ""
    title: str = ""
    iteration_id: int
    iteration_label: str = ""
    project_id: Optional[int] = None
    project_name: Optional[str] = None
    planned_version: str = ""
    owner: str = ""
    owner_group: str = ""
    #: 进展口径与度量看板共用一份（routers/_req_progress.py）
    done: bool = False
    changed: bool = False
    completion: float = 0.0


class ReqLinkOut(BaseModel):
    id: int
    product_req_id: int
    domain_req_id: int
    remark: str = ""
    #: 两侧不在同一个迭代（正常情况，见 models.IterationRequirementLink 的说明）
    cross_iteration: bool = False
    #: 两侧都填了计划交付版本、但**不是同一个版本**。只报"不一致"不报"谁更晚"
    version_mismatch: bool = False
    product: ReqLinkSide
    domain: ReqLinkSide


class ReqLinkCreate(BaseModel):
    product_req_id: int
    domain_req_id: int
    remark: Optional[str] = ""


class ReqLinkUpdate(BaseModel):
    remark: Optional[str] = None


# ===== Roadmap =====
class RoadmapPhaseBase(BaseModel):
    name: str
    color: Optional[str] = "#409EFF"
    start_year: int
    start_month: int
    end_year: int
    end_month: int
    goal: Optional[str] = ""
    core_products: Optional[str] = ""
    scenarios: Optional[str] = ""
    sort_order: Optional[int] = 0


class RoadmapPhaseCreate(RoadmapPhaseBase):
    project_id: int


class RoadmapPhaseUpdate(BaseModel):
    version: int
    name: Optional[str] = None
    color: Optional[str] = None
    start_year: Optional[int] = None
    start_month: Optional[int] = None
    end_year: Optional[int] = None
    end_month: Optional[int] = None
    goal: Optional[str] = None
    core_products: Optional[str] = None
    scenarios: Optional[str] = None
    sort_order: Optional[int] = None


class RoadmapPhaseOut(RoadmapPhaseBase):
    id: int
    project_id: int
    version: int

    model_config = ConfigDict(from_attributes=True)


class RoadmapMilestoneBase(BaseModel):
    year: int
    month: int
    title: Optional[str] = ""
    description: Optional[str] = ""
    sort_order: Optional[int] = 0


class RoadmapMilestoneCreate(RoadmapMilestoneBase):
    project_id: int


class RoadmapMilestoneUpdate(BaseModel):
    year: Optional[int] = None
    month: Optional[int] = None
    title: Optional[str] = None
    description: Optional[str] = None
    sort_order: Optional[int] = None


class RoadmapMilestoneOut(RoadmapMilestoneBase):
    id: int
    project_id: int

    model_config = ConfigDict(from_attributes=True)


class RoadmapProjectBase(BaseModel):
    name: str
    description: Optional[str] = ""
    year: Optional[int] = None
    granularity: Optional[str] = "quarter"
    sort_order: Optional[int] = 0
    is_active: Optional[bool] = True


class RoadmapProjectCreate(RoadmapProjectBase):
    pass


class RoadmapProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    year: Optional[int] = None
    granularity: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class RoadmapProjectOut(RoadmapProjectBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class RoadmapProjectDetailOut(RoadmapProjectOut):
    phases: List[RoadmapPhaseOut] = []
    milestones: List[RoadmapMilestoneOut] = []


# ===== 版本三层：MajorVersion（大版本）/ ReleaseVersion（版本）/ IterationVersion（迭代版本） =====
# planned_date / actual_release_date / range_* 都是**用户填的日期**，一律用 datetime 而非
# LocalDT——标成 LocalDT 会凭空加 8 小时。只有 branched_at 是服务端盖章的，用 LocalDT。
class IterationVersionBase(BaseModel):
    version_no: str
    title: Optional[str] = ""
    planned_date: Optional[datetime] = None
    actual_release_date: Optional[datetime] = None   # 用户填写，不标 LocalDT
    sort_order: Optional[int] = 0


class IterationVersionCreate(IterationVersionBase):
    release_version_id: int


class IterationVersionUpdate(BaseModel):
    version_no: Optional[str] = None
    title: Optional[str] = None
    planned_date: Optional[datetime] = None
    actual_release_date: Optional[datetime] = None
    sort_order: Optional[int] = None
    release_version_id: Optional[int] = None   # 挂到别的版本下（改错父级时用）


class IterationVersionOut(IterationVersionBase):
    id: int
    release_version_id: Optional[int] = None
    major_version_id: int

    model_config = ConfigDict(from_attributes=True)


class ReleaseVersionBase(BaseModel):
    version_no: str
    title: Optional[str] = ""
    description: Optional[str] = ""
    planned_date: Optional[datetime] = None
    actual_release_date: Optional[datetime] = None
    sort_order: Optional[int] = 0


class ReleaseVersionCreate(ReleaseVersionBase):
    major_version_id: int


class ReleaseVersionUpdate(BaseModel):
    version_no: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    planned_date: Optional[datetime] = None
    actual_release_date: Optional[datetime] = None
    sort_order: Optional[int] = None
    major_version_id: Optional[int] = None     # 挂到别的大版本下（迁移后归位时用）


class ReleaseVersionOut(ReleaseVersionBase):
    id: int
    major_version_id: int

    model_config = ConfigDict(from_attributes=True)


class ReleaseVersionDetailOut(ReleaseVersionOut):
    iteration_versions: List[IterationVersionOut] = []


class MajorVersionBase(BaseModel):
    version_no: str
    title: Optional[str] = ""
    description: Optional[str] = ""
    range_start: Optional[datetime] = None
    range_end: Optional[datetime] = None
    branch_name: Optional[str] = ""
    sort_order: Optional[int] = 0


class MajorVersionCreate(MajorVersionBase):
    project_id: Optional[int] = None


class MajorVersionUpdate(BaseModel):
    version_no: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    range_start: Optional[datetime] = None
    range_end: Optional[datetime] = None
    branch_name: Optional[str] = None
    sort_order: Optional[int] = None
    # line / branched_at 不在这里：主干只能通过 POST /major-versions/{id}/set-master 切换，
    # 那里才会把原主干降级。开放成普通字段就会出现两个主干。


class VersionReorderIn(BaseModel):
    """按 ids 给出的先后重排同一父级下的兄弟节点。

    只带顺序，不带别的字段——排序是一次整体操作，逐个 PUT sort_order 会在中途被别人
    的读打断，出现「排到一半」的顺序。parent_id 的含义随层级而变：
    大版本＝里程碑项目 id（可空＝未挂项目的那批），版本＝大版本 id，迭代版本＝版本 id。
    """
    parent_id: Optional[int] = None
    ids: List[int] = []


class MajorVersionOut(MajorVersionBase):
    id: int
    project_id: Optional[int] = None
    line: Optional[str] = enums.VERSION_LINE_DEFAULT
    branched_at: Optional[LocalDT] = None

    model_config = ConfigDict(from_attributes=True)


class MajorVersionDetailOut(MajorVersionOut):
    release_versions: List[ReleaseVersionDetailOut] = []


# ===== Stakeholder =====
class ProjectContactBase(BaseModel):
    col1: Optional[str] = ""
    col2: Optional[str] = ""


class ProjectContactCreate(ProjectContactBase):
    pass


class ProjectContactUpdate(ProjectContactBase):
    pass


class ProjectContactOut(ProjectContactBase):
    id: int
    sort_order: int = 0

    model_config = ConfigDict(from_attributes=True)


class BattlefieldBase(BaseModel):
    battlefield: Optional[str] = ""
    region: Optional[str] = ""
    service: Optional[str] = ""
    contact1: Optional[str] = ""
    apps: Optional[str] = ""
    contact2: Optional[str] = ""


class BattlefieldCreate(BattlefieldBase):
    pass


class BattlefieldUpdate(BattlefieldBase):
    pass


class BattlefieldOut(BattlefieldBase):
    id: int
    sort_order: int = 0

    model_config = ConfigDict(from_attributes=True)


# 关键特性 × 项目 的 FO / SE / TFO
class FeatureOwnerBase(BaseModel):
    key_feature_id: int
    project_id: Optional[int] = None
    fo: Optional[str] = ""
    se: Optional[str] = ""
    tfo: Optional[str] = ""
    remark: Optional[str] = ""


class FeatureOwnerCreate(FeatureOwnerBase):
    pass


class FeatureOwnerUpdate(BaseModel):
    key_feature_id: Optional[int] = None
    project_id: Optional[int] = None
    fo: Optional[str] = None
    se: Optional[str] = None
    tfo: Optional[str] = None
    remark: Optional[str] = None
    sort_order: Optional[int] = None


class FeatureOwnerOut(FeatureOwnerBase):
    """出接口时回填特性名 / 项目名，并把「继承来的」值与「这一行自己填的」分开给。

    只给一个最终值的话，页面上分不清这个名字是本项目填的还是从特性上继承来的，
    改的人会以为自己在改本项目的值（同 domain_issue_targets 的继承目标）。
    """
    id: int
    sort_order: int = 0
    feature_name: str = ""          # 响应字段，非模型列
    feature_status: str = ""
    project_name: str = ""
    fo_effective: str = ""          # 本行填了就是本行的，没填则是特性上的
    se_effective: str = ""
    fo_inherited: bool = False
    se_inherited: bool = False

    model_config = ConfigDict(from_attributes=True)


# ===== Auth / User =====
class UserBase(BaseModel):
    username: str
    full_name: Optional[str] = ""
    emp_no: Optional[str] = ""
    job_title: Optional[str] = ""
    group_id: Optional[int] = None


class UserCreate(UserBase):
    password: Optional[str] = None  # 纯档案（can_login=false）可不填
    role: Optional[str] = "normal"
    can_login: Optional[bool] = True


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    emp_no: Optional[str] = None
    job_title: Optional[str] = None
    group_id: Optional[int] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    can_login: Optional[bool] = None
    password: Optional[str] = None


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    emp_no: str = ""
    job_title: str = ""
    group_id: Optional[int] = None
    group_name: Optional[str] = None       # 由 router 显式填充
    dept_id: Optional[int] = None          # 由 router 显式填充
    dept_name: Optional[str] = None        # 由 router 显式填充
    role: str
    is_active: bool
    can_login: bool = True
    auth_provider: str
    created_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


# ===== Notification / Subscription =====
class NotificationOut(BaseModel):
    id: int
    kind: str
    title: str
    body: str = ""
    link: str = ""
    source_type: str = ""
    source_id: int = 0
    is_read: bool = False
    is_broadcast: bool = False
    actor_id: Optional[int] = None
    actor_name: Optional[str] = None
    created_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    items: List[NotificationOut]
    unread_count: int
    total: int


class BroadcastPayload(BaseModel):
    title: str
    body: Optional[str] = ""
    link: Optional[str] = ""
    kind: Optional[str] = "broadcast"


class SubscriptionOut(BaseModel):
    id: int
    source_type: str
    source_id: Optional[int]
    events: str = "*"
    created_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


class SubscriptionPayload(BaseModel):
    source_type: str
    source_id: Optional[int] = None
    events: Optional[str] = "*"


# ===== ResourceGroup（部门 / PL 组）=====
class ResourceGroupBase(BaseModel):
    code: str
    name: str
    kind: str = "pl"              # "dept" / "pl"
    parent_id: Optional[int] = None
    leader_id: Optional[int] = None
    sort_order: Optional[int] = 0
    is_active: Optional[bool] = True
    remark: Optional[str] = ""


class ResourceGroupCreate(ResourceGroupBase):
    pass


class ResourceGroupUpdate(BaseModel):
    # code 不可改；name/parent/leader 等可改
    name: Optional[str] = None
    parent_id: Optional[int] = None
    leader_id: Optional[int] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None
    remark: Optional[str] = None


class ResourceGroupOut(ResourceGroupBase):
    id: int
    parent_name: Optional[str] = None
    leader_name: Optional[str] = None
    member_count: Optional[int] = 0
    created_at: LocalDT
    updated_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    username: str
    password: str


class PasswordChangeRequest(BaseModel):
    old_password: str
    new_password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    full_name: Optional[str] = ""


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ===== OperationLog =====
class OperationLogOut(BaseModel):
    id: int
    created_at: LocalDT
    user_id: Optional[int] = None
    username: str
    action: str
    target: str
    target_id: str
    detail: str
    ip: str
    user_agent: str

    model_config = ConfigDict(from_attributes=True)


class OperationLogPage(BaseModel):
    total: int
    items: List[OperationLogOut]


# ===== Handbook =====
class HandbookCategoryBase(BaseModel):
    name: str
    sort_order: Optional[int] = 0


class HandbookCategoryCreate(HandbookCategoryBase):
    pass


class HandbookCategoryUpdate(BaseModel):
    name: Optional[str] = None
    sort_order: Optional[int] = None


class HandbookItemBase(BaseModel):
    title: str
    kind: str = "link"   # "link" or "file"
    url: Optional[str] = ""
    description: Optional[str] = ""
    owner: Optional[str] = ""
    sort_order: Optional[int] = 0


class HandbookItemCreate(HandbookItemBase):
    category_id: int


class HandbookItemUpdate(BaseModel):
    category_id: Optional[int] = None
    title: Optional[str] = None
    kind: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    owner: Optional[str] = None
    sort_order: Optional[int] = None


class HandbookItemOut(HandbookItemBase):
    id: int
    category_id: int
    file_path: str = ""
    file_name: str = ""
    file_size: int = 0
    created_at: LocalDT
    updated_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


class HandbookCategoryOut(HandbookCategoryBase):
    id: int
    items: List[HandbookItemOut] = []

    model_config = ConfigDict(from_attributes=True)


# ===== Special =====
class SpecialBase(BaseModel):
    name: str
    kind: Optional[str] = "special"  # special / assault
    owner: Optional[str] = ""
    sort_order: Optional[int] = 0
    is_active: Optional[bool] = True
    email_to: Optional[str] = ""
    email_cc: Optional[str] = ""
    email_subject_tpl: Optional[str] = ""


class SpecialCreate(SpecialBase):
    # 建专项时可直接套一份版式模板（可空＝用默认版式）。仅创建时有意义，
    # 故不出现在 SpecialUpdate 里；改版式走 POST /{sid}/apply-template
    template_id: Optional[int] = None


class SpecialUpdate(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    owner: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None
    email_to: Optional[str] = None
    email_cc: Optional[str] = None
    email_subject_tpl: Optional[str] = None


class SpecialOut(SpecialBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class SpecialContentUpdate(BaseModel):
    version: int
    goal: Optional[str] = None
    progress_summary: Optional[str] = None
    help_request: Optional[str] = None
    milestones_json: Optional[str] = None
    formation_json: Optional[str] = None
    extra_grids_json: Optional[str] = None
    section_order_json: Optional[str] = None
    section_config_json: Optional[str] = None


class SpecialContentOut(BaseModel):
    id: int
    special_id: int
    goal: str = ""
    progress_summary: str = ""
    help_request: str = ""
    panorama_image_path: str = ""
    panorama_image_name: str = ""
    milestones_json: str = "[]"
    formation_json: str = '{"headers":[],"rows":[]}'
    extra_grids_json: str = "[]"
    section_order_json: str = "[]"
    section_config_json: str = "{}"
    version: int = 0
    updated_at: Optional[LocalDT] = None

    model_config = ConfigDict(from_attributes=True)


class SpecialItemBase(BaseModel):
    workload: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    seq: Optional[int] = 0
    content: Optional[str] = ""
    progress: Optional[str] = ""
    owner: Optional[str] = ""
    planned_close_date: Optional[str] = ""
    status: Optional[str] = "open"
    sort_order: Optional[int] = 0


class SpecialItemCreate(SpecialItemBase):
    special_id: int


class SpecialItemUpdate(SpecialItemBase):
    pass


class SpecialItemOut(SpecialItemBase):
    id: int
    special_id: int

    model_config = ConfigDict(from_attributes=True)


class SpecialDetailOut(SpecialOut):
    content: Optional[SpecialContentOut] = None
    tasks: List[SpecialItemOut] = []
    risks: List[SpecialItemOut] = []


class SpecialLockOut(BaseModel):
    """编辑锁状态。

    - locked: 当前是否有人正持有（未过期）的锁
    - mine: 该锁是否归当前请求用户
    - by / by_user_id / since: 持锁人信息
    - ttl: 锁的存活秒数（前端据此安排心跳与过期判断）
    """
    locked: bool = False
    mine: bool = False
    by: Optional[str] = None
    by_user_id: Optional[int] = None
    # acquired_at 也是服务端盖的（utcnow），同样走 LocalDT。前端 fmtSince() 里
    # 那段"无时区后缀就补 Z"的兜底因此不再被触发，留着不影响。
    since: Optional[LocalDT] = None
    ttl: int = 180


# ─── 专项总览（跨专项的一张表）────────────────────────────────────────────────


class SpecialOverviewRisk(BaseModel):
    """总览「关键风险和措施」一列里的一条。

    content＝风险本身，progress＝当前进展也就是措施——两者在 special_risks 里
    就是两列，合成一段字符串会让前端再也拆不开（要按超期加粗、要点进去定位）。
    """
    id: int
    content: str = ""
    progress: str = ""
    owner: str = ""
    planned_close_date: str = ""
    overdue: bool = False


class SpecialOverviewRow(BaseModel):
    """总览表的一行＝一个专项。文本列一律是**剥过 HTML 的纯文本**：
    这张表是拿来横向扫的，富文本样式在这儿只会让每行高矮不一。
    截断交给前端（能展开、能点进详情），服务端不截——截了就再也找不回来。
    """
    seq: int                       # 表内序号，1 起；跟着侧栏顺序走，不是 id
    id: int
    name: str
    kind: str = "special"
    kind_label: str = "专项"
    owner: str = ""
    goal: str = ""
    progress: str = ""
    risks: List[SpecialOverviewRisk] = []
    # 最终点灯＝手工覆盖优先，没覆盖时用自动推的。三个字段都给出去，
    # 页面才说得清"这个灯是人拍的还是算出来的"——只给最终值的话，
    # 风险都闭环了灯还是红，没人知道是覆盖忘了清还是规则算错了。
    light: str = "gray"
    light_auto: str = "gray"
    light_manual: str = ""
    light_reason: str = ""         # 一句话说明自动档是怎么推出来的
    risk_total: int = 0
    risk_open: int = 0
    risk_overdue: int = 0
    version: int = 0               # content 的乐观锁版本，改点灯时原样带回来


class SpecialOverviewLightUpdate(BaseModel):
    """改某个专项的总览点灯。light 传空串＝清掉覆盖回到自动。"""
    version: int
    light: str = ""


# ─── 专项模板（版式预设，主数据）──────────────────────────────────────────────

class SpecialTemplateBase(BaseModel):
    name: str
    kind: Optional[str] = ""          # special / assault / ""=通用
    description: Optional[str] = ""
    # {"order":[...], "config":{key:{title,enabled}}, "blocks":[...]}
    # 结构校验在路由里做（要按内置分段白名单逐 key 判），此处只保证是字符串
    layout_json: Optional[str] = '{"order":[],"config":{},"blocks":[]}'
    is_active: Optional[bool] = True
    sort_order: Optional[int] = 0


class SpecialTemplateCreate(SpecialTemplateBase):
    pass


class SpecialTemplateUpdate(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    description: Optional[str] = None
    layout_json: Optional[str] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None


class SpecialTemplateOut(SpecialTemplateBase):
    id: int
    created_at: Optional[LocalDT] = None
    updated_at: Optional[LocalDT] = None

    model_config = ConfigDict(from_attributes=True)


class SpecialApplyTemplate(BaseModel):
    """套用模板到某专项。

    version 走与 PUT /content 相同的乐观锁口径：不一致返回 409。
    """
    template_id: int
    version: int


class FormationMemberBase(BaseModel):
    name: str
    emp_no: Optional[str] = ""
    pl_group: Optional[str] = ""
    role: Optional[str] = ""
    special_attach: Optional[str] = ""
    allocation: Optional[str] = ""
    remark: Optional[str] = ""
    sort_order: Optional[int] = 0


class FormationMemberCreate(FormationMemberBase):
    pass


class FormationMemberUpdate(BaseModel):
    name: Optional[str] = None
    emp_no: Optional[str] = None
    pl_group: Optional[str] = None
    role: Optional[str] = None
    special_attach: Optional[str] = None
    allocation: Optional[str] = None
    remark: Optional[str] = None
    sort_order: Optional[int] = None


class FormationMemberOut(FormationMemberBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class FormationImageOut(BaseModel):
    image_path: str = ""
    image_name: str = ""
    updated_at: Optional[LocalDT] = None

    model_config = ConfigDict(from_attributes=True)


class SpecialReportDraft(BaseModel):
    """周报草稿：纯文本，前端可编辑后复制/导出 mailto。"""
    subject: str
    to: str
    cc: str
    body: str


# ===== Domain（领域管理：按 PL 组聚合）=====
class DomainRiskItem(BaseModel):
    content: str = ""
    type: str = "风险"            # 风险 / 求助
    status: str = ""


class DomainReqSummary(BaseModel):
    total: int = 0                # 已剔除「已变更」后的条数，下面几档都基于它
    done: int = 0
    in_progress: int = 0
    not_started: int = 0
    delayed: int = 0
    changed: int = 0              # 因标了「已变更」而整行排除的条数
    by_priority: dict = {}        # {"P0": n, "P1": n, ...}


class DomainIssueSummary(BaseModel):
    available: bool = True        # 数据源不可读时为 False
    total: int = 0
    score: float = 0.0            # 加权总分：致命10 严重3 一般1 提示0.1
    by_severity: dict = {}        # {"致命": n, "严重": n, "一般": n, "提示": n}
    file_mtime: Optional[str] = None   # Excel 源：文件时间；快照源：采集日期
    note: Optional[str] = None     # available=False 时的原因
    source: str = ""               # snapshot（问题单管理采集）/ excel（报表文件）
    project: Optional[str] = None  # 快照源的项目/版本
    target_total: Optional[int] = None    # 管理员设定的数量目标（未设为空）
    target_score: Optional[float] = None  # 管理员设定的加权分目标
    over_total: bool = False       # 数量超目标
    over_score: bool = False       # 加权分超目标
    # 超过「预计闭环时间」还没处理的条数。在快照里 ＝ 还没处理（关闭/撤销在采集时
    # 就剔掉了），与「解决＝从快照里消失」同一套口径。
    overdue: int = 0
    # 没填预计闭环时间、因而算不出是否超期的条数。**必须一起报**：DTS 那列是选填的，
    # 没接上时全库都空，此时「超期 0」会被读成"一条都没超期"，而实际是算不出来。
    overdue_unknown: int = 0


class DomainProjectOpt(BaseModel):
    """领域总览顶部「问题单项目」选择器的一个可选项。"""
    project: str
    latest_date: Optional[str] = None   # 最新快照日 YYYY-MM-DD（无快照为空）
    total: int = 0                      # 最新快照的问题单总数


class DomainIterationOpt(BaseModel):
    """领域管理顶部「月份选择器」的一个可选项（= 一个年度迭代）。"""
    year: int
    month: int
    status: str = ""               # planning / in_progress / done
    label: str = ""                # "2026年6月"
    in_progress: bool = False


class DomainVersionOpt(BaseModel):
    """领域总览顶部「按版本」标签的一个可选项（= 一个版本，C10SPC101 这一层）。

    只列出**当前挂着领域需求**的版本，req_count 就是挂着多少条；
    全量列版本的话一排标签里大半点进去是空的。
    """
    id: int                        # release_versions.id
    version_no: str = ""
    major_version_no: str = ""
    req_count: int = 0


class DomainContentUpdate(BaseModel):
    recent_work: Optional[str] = None
    risks: Optional[List[DomainRiskItem]] = None
    version: int


class DomainRowOut(BaseModel):
    group_id: int
    code: str
    name: str
    dept_name: Optional[str] = None
    leader_name: Optional[str] = None
    member_count: int = 0
    req_summary: DomainReqSummary
    issue_summary: DomainIssueSummary
    recent_work: str = ""
    risks: List[DomainRiskItem] = []
    version: int = 0
    hidden: bool = False           # 在领域管理中被移除/不管理


class DomainListOut(BaseModel):
    iteration_label: str = ""      # 当前生效口径标签，如 "2026年6月"
    selected_year: Optional[int] = None     # 选中的月份（未选时为空＝进行中口径）
    selected_month: Optional[int] = None
    iterations: List[DomainIterationOpt] = []   # 可选月份列表（年度迭代）
    versions: List[DomainVersionOpt] = []       # 可选版本列表（只含挂着需求的版本）
    selected_release_version_id: Optional[int] = None   # 非空＝当前是「按版本」口径，此时 year/month 不生效
    projects: List[DomainProjectOpt] = []       # 可选问题单项目（来自问题单管理的快照）
    selected_project: Optional[str] = None      # 当前生效的问题单项目
    rows: List[DomainRowOut] = []


class DomainVisibilityUpdate(BaseModel):
    hidden: bool                   # True=从领域管理移除（隐藏），False=恢复


# ===== 领域 · 事务与风险跟踪 =====
class DomainTaskBase(BaseModel):
    seq: Optional[int] = 0
    content: Optional[str] = ""
    priority: Optional[str] = "中"          # 高 / 中 / 低
    risk_level: Optional[str] = ""          # 高 / 中 / 低，空＝事务行（与优先级不同口径）
    progress: Optional[str] = ""
    domain_id: Optional[int] = None         # 责任领域（PL 组）
    owner_id: Optional[int] = None          # 责任人（具体的人，领域只到组）
    planned_close_date: Optional[datetime] = None
    status: Optional[str] = "OPEN"          # OPEN / CLOSED / 挂起
    sort_order: Optional[int] = 0


class DomainTaskCreate(DomainTaskBase):
    @field_validator("risk_level")
    @classmethod
    def _v_risk_level(cls, v):
        return enums.norm_domain_risk_level(v)


class DomainTaskUpdate(BaseModel):
    version: int
    seq: Optional[int] = None
    content: Optional[str] = None
    priority: Optional[str] = None
    risk_level: Optional[str] = None
    progress: Optional[str] = None
    domain_id: Optional[int] = None
    owner_id: Optional[int] = None
    planned_close_date: Optional[datetime] = None
    status: Optional[str] = None
    sort_order: Optional[int] = None

    @field_validator("risk_level")
    @classmethod
    def _v_risk_level(cls, v):
        # partial 对等级没有意义：空就是"清掉"，不是"不修改"
        return enums.norm_domain_risk_level(v)


class DomainTaskOut(DomainTaskBase):
    id: int
    domain_name: Optional[str] = None       # 由后端解析回填
    owner_name: Optional[str] = None
    version: int

    model_config = ConfigDict(from_attributes=True)


# ===== 领域 · 遗留问题 =====
class DomainLegacyIssueBase(BaseModel):
    seq: Optional[int] = 0
    title: Optional[str] = ""
    status: Optional[str] = "OPEN"          # OPEN / CLOSED / pending
    owner_id: Optional[int] = None          # 当前责任人
    reporter_id: Optional[int] = None       # 提出人
    confirmer_id: Optional[int] = None      # 确认人
    participants: Optional[List[int]] = []  # 参与人（用户 id，多选）
    domain_id: Optional[int] = None         # 所属领域（PL 组）
    planned_date: Optional[datetime] = None  # 用户填写的日期，不标 LocalDT
    priority: Optional[str] = "中"          # 高 / 中 / 低
    progress: Optional[str] = ""            # 当前进展（富文本 HTML，入库前清洗）
    remark: Optional[str] = ""
    sort_order: Optional[int] = 0


class DomainLegacyIssueCreate(DomainLegacyIssueBase):
    @field_validator("status")
    @classmethod
    def _v_status(cls, v):
        return enums.norm_domain_legacy_status(v)

    @field_validator("priority")
    @classmethod
    def _v_priority(cls, v):
        return enums.norm_domain_priority(v)


class DomainLegacyIssueUpdate(BaseModel):
    version: int
    seq: Optional[int] = None
    title: Optional[str] = None
    status: Optional[str] = None
    owner_id: Optional[int] = None
    reporter_id: Optional[int] = None
    confirmer_id: Optional[int] = None
    participants: Optional[List[int]] = None
    domain_id: Optional[int] = None
    planned_date: Optional[datetime] = None
    priority: Optional[str] = None
    progress: Optional[str] = None
    remark: Optional[str] = None
    sort_order: Optional[int] = None

    @field_validator("status")
    @classmethod
    def _v_status(cls, v):
        return enums.norm_domain_legacy_status(v, partial=True)

    @field_validator("priority")
    @classmethod
    def _v_priority(cls, v):
        return enums.norm_domain_priority(v, partial=True)


class DomainLegacyIssueOut(DomainLegacyIssueBase):
    id: int
    owner_name: Optional[str] = None        # 后端按 FK 回填，前端直接展示
    reporter_name: Optional[str] = None
    confirmer_name: Optional[str] = None
    participant_names: List[str] = []
    domain_name: Optional[str] = None
    version: int

    model_config = ConfigDict(from_attributes=True)


# ===== 领域 · 问题单目标（仅 admin 可写）=====
class DomainIssueTargetItem(BaseModel):
    group_id: int
    target_total: Optional[int] = None      # 空＝清除该领域的数量目标
    target_score: Optional[float] = None
    remark: Optional[str] = ""


class DomainIssueTargetsUpdate(BaseModel):
    project: str = ""                       # 与 issue_snapshots.project 同取值
    items: List[DomainIssueTargetItem] = []


# ===== 客户面调试版本（T 版本）+ 诉求收集 =====
class DebugVersionBase(BaseModel):
    version_no: str
    baseline_version: Optional[str] = ""
    target_customer_id: Optional[int] = None
    planned_release_date: Optional[datetime] = None
    release_date: Optional[datetime] = None
    merge_offline_cluster: Optional[str] = ""
    merge_online_flow: Optional[str] = ""
    merge_offline_analysis: Optional[str] = ""
    selfcheck_archive: Optional[str] = ""
    sort_order: Optional[int] = 0


class DebugVersionCreate(DebugVersionBase):
    pass


class DebugVersionUpdate(BaseModel):
    version: int
    version_no: Optional[str] = None
    baseline_version: Optional[str] = None
    target_customer_id: Optional[int] = None
    planned_release_date: Optional[datetime] = None
    release_date: Optional[datetime] = None
    merge_offline_cluster: Optional[str] = None
    merge_online_flow: Optional[str] = None
    merge_offline_analysis: Optional[str] = None
    selfcheck_archive: Optional[str] = None
    sort_order: Optional[int] = None


class DebugVersionOut(DebugVersionBase):
    id: int
    target_customer_name: Optional[str] = None   # 由后端解析回填
    version: int

    model_config = ConfigDict(from_attributes=True)


class DebugDemandBase(BaseModel):
    seq: Optional[int] = 0
    demand: Optional[str] = ""
    problem_solved: Optional[str] = ""
    feature: Optional[str] = ""
    battlefields: Optional[List[int]] = []       # 客户 id 列表（涉及战场）
    expected_time: Optional[str] = ""
    actual_version: Optional[str] = ""
    sort_order: Optional[int] = 0


class DebugDemandCreate(DebugDemandBase):
    pass


class DebugDemandUpdate(BaseModel):
    version: int
    seq: Optional[int] = None
    demand: Optional[str] = None
    problem_solved: Optional[str] = None
    feature: Optional[str] = None
    battlefields: Optional[List[int]] = None
    expected_time: Optional[str] = None
    actual_version: Optional[str] = None
    sort_order: Optional[int] = None


class DebugDemandOut(DebugDemandBase):
    id: int
    battlefield_names: List[str] = []            # 由后端解析回填
    version: int


class DebugDashboardMonth(BaseModel):
    month: str                  # "2026-06" 或 "未排期"
    total: int = 0
    by_customer: dict = {}      # {客户名: 数量}


class DebugDashboardOut(BaseModel):
    customers: List[str] = []   # 列顺序：出现过的目标客户名
    months: List[DebugDashboardMonth] = []


# ===== 现场调试版本 · 接受版本姓名列表 =====
class DebugRecipientBase(BaseModel):
    name: Optional[str] = ""
    role: Optional[str] = ""
    received: Optional[bool] = False
    sort_order: Optional[int] = 0


class DebugRecipientCreate(DebugRecipientBase):
    pass


class DebugRecipientUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    received: Optional[bool] = None
    sort_order: Optional[int] = None


class DebugRecipientOut(DebugRecipientBase):
    id: int
    debug_version_id: int

    model_config = ConfigDict(from_attributes=True)


# ===== Business trip（成员出差管理） =====
class BusinessTripBase(BaseModel):
    user_id: Optional[int] = None
    customer_id: Optional[int] = None
    project_id: Optional[int] = None          # 支撑项目（roadmap_projects）
    support_mode: Optional[str] = None        # 现场支撑 / 线上支撑
    man_days: Optional[float] = None          # 工作量（人天），留空按日历天推导
    location: Optional[str] = ""
    purpose: Optional[str] = ""
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    cancelled: Optional[bool] = False
    remark: Optional[str] = ""
    sort_order: Optional[int] = 0


# norm_support_mode 只挂 Create / Update，不挂 Base——Out 继承 Base 且走 from_attributes
# 读库，老库里 support_mode 为空的行会让读取直接 422（见 CLAUDE.md「枚举：单一来源」）。
class BusinessTripCreate(BusinessTripBase):
    @field_validator("support_mode")
    @classmethod
    def _v_mode(cls, v):
        return enums.norm_support_mode(v)

    @field_validator("man_days")
    @classmethod
    def _v_man_days(cls, v):
        if v is not None and v < 0:
            raise ValueError("工作量（人天）不能为负")
        return v


class BusinessTripUpdate(BaseModel):
    version: int
    user_id: Optional[int] = None
    customer_id: Optional[int] = None
    project_id: Optional[int] = None
    support_mode: Optional[str] = None
    man_days: Optional[float] = None
    location: Optional[str] = None
    purpose: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    cancelled: Optional[bool] = None
    remark: Optional[str] = None
    sort_order: Optional[int] = None

    @field_validator("support_mode")
    @classmethod
    def _v_mode(cls, v):
        return enums.norm_support_mode(v, partial=True)

    @field_validator("man_days")
    @classmethod
    def _v_man_days(cls, v):
        if v is not None and v < 0:
            raise ValueError("工作量（人天）不能为负")
        return v


class BusinessTripOut(BusinessTripBase):
    id: int
    user_name: Optional[str] = None       # 由后端解析回填
    user_group: Optional[str] = None      # 支撑人所属 PL 组（展示用）
    customer_name: Optional[str] = None   # 由后端解析回填
    project_name: Optional[str] = None    # 由后端解析回填
    status: str = ""                      # 计划中/进行中/已完成/已取消（按日期推导）
    calc_man_days: float = 0              # 整段人天：man_days 填了用它，否则日历天数
    version: int

    model_config = ConfigDict(from_attributes=True)


class TripDimStat(BaseModel):
    """看板某一维度（战场/人/领域/项目/方式）的区间统计项。"""
    name: str
    count: int = 0            # 区间内支撑人次
    man_days: float = 0       # 区间内工作量（人天）


class BusinessTripDashboardOut(BaseModel):
    on_trip_now: int = 0     # 当前支撑中人次（now 快照）
    planned: int = 0         # 计划中人次（now 快照）
    range_label: str = ""    # 区间口径标签，如 "2026-06-01 ~ 2026-06-30"
    range_total: int = 0     # 区间内支撑人次合计
    range_man_days: float = 0        # 区间内工作量合计（人天）
    onsite_man_days: float = 0       # 其中：现场支撑
    online_man_days: float = 0       # 其中：线上支撑
    by_customer: List[TripDimStat] = []   # 区间内按战场
    by_person: List[TripDimStat] = []     # 区间内按支撑人
    by_domain: List[TripDimStat] = []     # 区间内按领域（支撑人所属 PL 组）
    by_project: List[TripDimStat] = []    # 区间内按支撑项目
    by_mode: List[TripDimStat] = []       # 区间内按支撑方式（现场/线上）


# ===== 问题单跟踪（进展 + 合入计划）=====
# 问题单本身不入库（明细在快照文件里），所以这是一张按「项目 + 缺陷编号」独立存的表，
# 与快照解耦——今天填的进展，明天的快照里照样看得到。见 models.IssueTrack。
class IssueTrackUpsert(BaseModel):
    project: str
    issue_id: str
    owner_group: Optional[str] = ""
    merge_status: Optional[str] = None
    progress: Optional[str] = None
    plan_version: Optional[str] = None
    merged_build: Optional[str] = None
    # 乐观锁：第一次填这条单时库里还没有行，所以可以不传（None ＝ 新建）。
    # 已有行时必须带上从接口拿到的 version，不然拦不住"两个人同时改一条"。
    version: Optional[int] = None

    @field_validator("merge_status")
    @classmethod
    def _v_merge_status(cls, v):
        return enums.norm_issue_merge_status(v, partial=True)


class IssueTrackOut(BaseModel):
    id: int
    project: str
    issue_id: str
    owner_group: Optional[str] = ""
    merge_status: Optional[str] = ""
    progress: Optional[str] = ""
    plan_version: Optional[str] = ""
    plan_version_id: Optional[int] = None
    merged_build: Optional[str] = ""
    merged_build_id: Optional[int] = None
    updated_by: Optional[str] = ""
    version: int
    updated_at: Optional[LocalDT] = None

    model_config = ConfigDict(from_attributes=True)


# ─── 修订历史 / 整页存档 ──────────────────────────────────────────────────────

class FieldRevisionOut(BaseModel):
    id: int
    entity: str
    entity_label: str          # 实体中文名，前端不再各存一份对照表
    entity_id: int
    entity_title: str = ""     # 改动时那一行的首句；行被删掉后仍认得出是哪一条
    scope_key: str = ""
    field: str = ""
    field_label: str = ""
    old_value: str = ""
    new_value: str = ""
    # 出口再清洗一遍的 HTML：留痕里存的是**当时库里那个值**，而入口清洗是后加的，
    # 老数据没洗过（见 CLAUDE.md「富文本：入口清洗，出口也清洗」）。
    # 前端拿 *_html 直接渲染，不要自己去 v-html 那两个原始值。
    old_html: str = ""
    new_html: str = ""
    action: str = "update"
    username: str = ""
    created_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


class FieldRevisionPage(BaseModel):
    total: int
    items: List[FieldRevisionOut]


class RowAtOut(BaseModel):
    """某一行在某个时刻的样子。"""
    entity: str
    entity_id: int
    at: str
    exists: bool = True        # 行现在还在不在；不在时 fields 为空，去看删除记录
    fields: List[dict] = []    # [{field, label, value}]，按登记表顺序


class PageSnapshotOut(BaseModel):
    id: int
    kind: str
    kind_label: str
    ref_id: int
    label: str                 # 存档日 YYYY-MM-DD（本地，不做时区转换）
    title: str = ""
    reason: str = "weekly"
    created_by: str = ""
    created_at: LocalDT

    model_config = ConfigDict(from_attributes=True)


class PageSnapshotDetail(PageSnapshotOut):
    payload: dict = {}


class PageSnapshotTarget(BaseModel):
    """存档浏览页的左侧清单：有档的对象各一行。"""
    kind: str
    ref_id: int
    title: str = ""
    count: int = 0
    latest: str = ""           # 最近一份档的存档日


class PageSnapshotCreate(BaseModel):
    kind: str
    ref_id: int = 0


# ─── WBS：一份 WBS 挂在专项或机台调试上，行按 parent_id 分层，层数不限 ──────────
class WbsPlanBase(BaseModel):
    name: str
    kind: str = "special"
    special_id: Optional[int] = None
    machine_status_id: Optional[int] = None
    owner_user_id: Optional[int] = None
    description: str = ""


class WbsPlanCreate(WbsPlanBase):
    # norm_* 只挂 Create/Update，绝不挂 Base/Out：Out 继承 Base 又走 from_attributes
    # 读库，老库里的历史脏值会让读取直接 422（见 CLAUDE.md「枚举」）。
    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return enums.norm_wbs_kind(v)


class WbsPlanUpdate(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    special_id: Optional[int] = None
    machine_status_id: Optional[int] = None
    owner_user_id: Optional[int] = None
    description: Optional[str] = None
    version: Optional[int] = None       # 乐观锁：不一致返回 409

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return enums.norm_wbs_kind(v) if v is not None else v


class WbsPlanCopy(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Optional[str] = None
    special_id: Optional[int] = None
    machine_status_id: Optional[int] = None
    clear_progress: bool = True
    clear_issues_risks: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("请填写新的 WBS 名称")
        return value

    @field_validator("kind")
    @classmethod
    def _kind(cls, value):
        return enums.norm_wbs_kind(value) if value is not None else value


class WbsPlanOut(WbsPlanBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    owner: str = ""
    kind_label: str = ""            # 响应字段，非模型列
    ref_name: str = ""              # 归属对象的名字（专项名 / 客户+机台号）
    version: int = 0
    tree_version: int = 0
    created_at: LocalDT
    updated_at: LocalDT
    # 下面几个是整份 WBS 的汇总，由服务端算，**前端不重算**——两端各加一次迟早对不上
    total_days: float = 0.0
    progress_pct: int = 0
    leaf_count: int = 0
    row_count: int = 0
    max_depth: int = 0
    flagged: int = 0                # 待补录（缺负责人 / 缺工期）的叶子数
    excluded: int = 0               # 因「已变更 / 不涉及」不计入统计的叶子数
    excluded_days: float = 0.0
    planned_start: Optional[datetime] = None   # 用户填的日期，不转时区
    planned_end: Optional[datetime] = None


class WbsIssueRisk(BaseModel):
    kind: str = "问题"
    description: str = ""
    owner: str = ""
    progress: str = ""
    raised_on: Optional[date] = None
    resolved_on: Optional[date] = None

    @field_validator("kind")
    @classmethod
    def valid_kind(cls, value):
        if value not in ("问题", "风险"):
            raise ValueError("类型应为问题或风险")
        return value

    @field_validator("resolved_on")
    @classmethod
    def valid_resolution_date(cls, value, info):
        raised = info.data.get("raised_on")
        if value and raised and value < raised:
            raise ValueError("解决时间不能早于提出时间")
        return value


class WbsItemBase(BaseModel):
    name: str = ""
    deliverable: str = ""
    current_progress: str = ""
    issues_risks: List[WbsIssueRisk] = []
    dod: str = ""
    predecessor: str = ""
    owner_user_id: Optional[int] = None
    group_id: Optional[int] = None
    planned_start: Optional[datetime] = None
    planned_end: Optional[datetime] = None
    man_days: Optional[float] = None
    status: str = enums.PROGRESS_DEFAULT
    progress_pct: int = 0
    remark: str = ""


class WbsItemRef(BaseModel):
    """前置工作包的一条引用（响应用）。

    `code` / `name` 是**现算**的（同 `WbsItemOut.code`，编号不入库）。指向的行被
    删掉时 `missing=True` 并保留 id：静默丢掉的话，页面上那条前置凭空消失，
    没人说得清是本来就没填、还是关联断了（同 `overdue_unknown`：算不出来要说）。
    """
    id: int
    code: str = ""
    name: str = ""
    missing: bool = False


class WbsItemCreate(WbsItemBase):
    parent_id: Optional[int] = None

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        return enums.norm_progress(v)


class WbsItemUpdate(BaseModel):
    name: Optional[str] = None
    deliverable: Optional[str] = None
    current_progress: Optional[str] = None
    issues_risks: Optional[List[WbsIssueRisk]] = None
    dod: Optional[str] = None
    predecessor: Optional[str] = None
    owner_user_id: Optional[int] = None
    group_id: Optional[int] = None
    planned_start: Optional[datetime] = None
    planned_end: Optional[datetime] = None
    man_days: Optional[float] = None
    status: Optional[str] = None
    progress_pct: Optional[int] = None
    remark: Optional[str] = None
    # 前置关联：传 **id 列表**（不是编号）。服务端校验必须是同一份 WBS 里的行、
    # 不许指向自己，并去重保序后存成逗号串。传 [] ＝清空。
    predecessor_ids: Optional[List[int]] = None
    version: Optional[int] = None
    # parent_id **不在这里**：改层级走 /move，那一步还要重排 sort_order 并防环，
    # 做成普通字段的话前端一个 PUT 就能把一行挂到自己的子孙下面，整棵树从此读不出来。

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        return enums.norm_progress(v, partial=True) if v is not None else v


class WbsItemOut(WbsItemBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    plan_id: int
    parent_id: Optional[int] = None
    owner: str = ""
    owner_group: str = ""
    sort_order: int = 0
    version: int = 0
    # ── 以下全是响应字段，不是模型列 ──────────────────────────────────
    code: str = ""            # 1.2.3，按 parent_id + sort_order 现算，不入库
    depth: int = 1
    is_leaf: bool = True
    child_count: int = 0
    # 父行的这四个是从叶子汇总来的；叶子行就是它自己填的值
    roll_days: float = 0.0
    roll_pct: int = 0
    roll_start: Optional[datetime] = None
    roll_end: Optional[datetime] = None
    leaf_count: int = 0
    excluded: int = 0
    issues: List[str] = []    # 待补录提示：缺负责人 / 缺工期 / 已过计划完成日……
    predecessor_ids: str = ""             # 库里存的那一串 id（前端编辑时回填用）
    predecessors: List[WbsItemRef] = []   # 现算的编号与名字，页面据此画超链接


class WbsPlanDetail(WbsPlanOut):
    items: List[WbsItemOut] = []


class WbsReorder(BaseModel):
    """整体重写某个父级下的顺序。逐个 PUT sort_order 在中途失败会留下「排到一半」
    的顺序，而顺序错了不报错、只是看着不对（同版本三层的 /reorder）。"""
    parent_id: Optional[int] = None
    ids: List[int] = []
    tree_version: int


class WbsDelete(BaseModel):
    """删除子树前带回整棵树的结构版本，避免误删并发新增/移动的内容。"""
    tree_version: int


class WbsMove(BaseModel):
    """改层级：把一行连同它的子树挂到 new_parent_id 下（None＝提到最外层）。"""
    new_parent_id: Optional[int] = None
    version: Optional[int] = None
    tree_version: int
