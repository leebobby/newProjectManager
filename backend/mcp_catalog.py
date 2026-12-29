"""Public business-data registry for MCP. No arbitrary tables or model discovery."""
from dataclasses import dataclass

import models


@dataclass(frozen=True)
class Source:
    model_name: str
    module: str
    label: str
    fields: tuple[str, ...]
    admin: bool = False
    scope: str = ""

    @property
    def model(self):
        return getattr(models, self.model_name)


MODULES = {
    "customers": "客户、机台、版本履历、问题、License、SOW、定制需求",
    "versions": "项目路线图、大版本、发布版本、B版本、现场调试版本",
    "iterations": "年度迭代、产品需求SR、领域需求SR/AR和关联",
    "issues": "问题单明细、跟踪、快照、各组统计、趋势、新增解决",
    "specials": "专项/攻关、富文本进展、事务、风险、模板",
    "domains": "领域进展、风险、遗留问题、问题单目标",
    "wbs": "WBS计划、任务树、进展、依赖、问题与风险",
    "people": "人员、组织领域、项目阵型、干系人、出差支撑",
    "handbook": "一本通分类、文档说明、链接和附件目录",
    "history": "字段修订历史、整页历史存档",
    "notifications": "当前账号的通知、已读记录和订阅",
    "settings": "项目名称、业务词表和页面配置",
    "audit": "操作日志（仅管理员）",
}

# Every model/column must be queried or explicitly excluded with a reason.
# These declarations document omissions; they do not expose extra fields.
MODEL_EXCLUSIONS = {
    "SpecialEditLock": "专项编辑锁是短期协作运行状态，不属于项目业务查询记录。",
}

FIELD_EXCLUSIONS = {
    "User": {"password_hash": "认证凭据，禁止通过MCP查询。"},
    "MachineLicense": {"file_path": "服务器内部存储路径，查询返回文件元数据和下载入口。"},
    "MachineLicenseFile": {"file_path": "服务器内部存储路径，历史文件通过下载入口访问。"},
    "CustomerExtraValue": {"file_path": "服务器内部存储路径，附件通过下载入口访问。"},
    "ProjectFormationImage": {"image_path": "服务器内部存储路径，图片通过下载入口访问。"},
    "HandbookItem": {"file_path": "服务器内部存储路径，文档通过下载入口访问。"},
    "SpecialContent": {"panorama_image_path": "服务器内部存储路径，全景图片通过下载入口访问。"},
    "IssueSnapshot": {"data_file": "服务器内部快照路径，明细通过issue_records读取。"},
    "IssueReportDaily": {"file_mtime": "Excel解析缓存的内部失效标记，不是业务时间。"},
}

# Explicit fields are generated once during development and reviewed in source.
# Adding a database column never makes it available to MCP automatically.
SOURCES = {
    'customers': Source('Customer', 'customers', '客户', tuple('id code display_name region industry intro key_focus remark is_active sort_order version created_at updated_at'.split())),
    'customer_aliases': Source('CustomerAlias', 'customers', '客户别名', tuple('id customer_id alias'.split())),
    'customer_status': Source('CustomerStatus', 'customers', '机台总览', tuple('id machine_id battlefield customer_id model current_stage field_version field_release_version_id network_status is_shipped attention_level customer_status recent_focus key_issues issue_url milestones_json version updated_at created_at'.split())),
    'machine_version_records': Source('MachineVersionRecord', 'customers', '机台升级计划和履历', tuple('id machine_status_id kind plan_id release_version_id major_version_id major_version_no project_name from_version target_version planned_date actual_date owner status verification note issue_ids_json changes_json version operator created_at updated_at'.split())),
    'customer_issues': Source('CustomerIssue', 'customers', '客户关键问题与现场事务', tuple('id machine_status_id customer_id kind description issue_ref merge_major_version_id merge_release_version_id urgency owner_user_id owner_name group_id owner_group progress_note category raised_at due_date closed_at status sort_order version created_at updated_at'.split())),
    'hardware_issues': Source('HardwareIssue', 'customers', '硬件问题与清零', tuple('id source issue_ref summary replaced_part issue_source group_id owner_group owner_user_id owner_name ccb_conclusion ship_clear_from clear_progress sop_status machine_cells_json extra_fields_json sort_order version created_at updated_at'.split())),
    'key_features': Source('KeyFeature', 'customers', '关键特性', tuple('id name status total_sr accepted_sr to_test_sr fo se intro attachments_json issue_feature sort_order version created_at updated_at'.split())),
    'machine_key_features': Source('MachineKeyFeature', 'customers', '机台关联特性', tuple('id machine_status_id feature_id'.split())),
    'sow_field_defs': Source('SowFieldDef', 'customers', 'SOW字段', tuple('id key label field_type options required sort_order is_active created_at updated_at'.split())),
    'sow_rows': Source('SowRow', 'customers', '机台SOW数据', tuple('id machine_status_id data sort_order version created_at updated_at'.split())),
    'machine_licenses': Source('MachineLicense', 'customers', '机台License授权', tuple('id machine_status_id file_name file_size remark uploaded_by uploaded_at created_at tool_id uuid throughput_package algorithm optional_features_json version file_version'.split())),
    'machine_license_files': Source('MachineLicenseFile', 'customers', 'License文件历史', tuple('id license_id file_version file_name file_size snapshot_json note uploaded_by uploaded_at'.split())),
    'customer_extra_fields': Source('CustomerExtraField', 'customers', '客户自定义字段', tuple('id key label sort_order is_active created_at updated_at'.split())),
    'customer_extra_values': Source('CustomerExtraValue', 'customers', '机台自定义内容及附件', tuple('id machine_status_id field_id text file_name file_size version updated_at'.split())),
    'customer_custom_reqs': Source('CustomerCustomReq', 'customers', '客户定制需求', tuple('id customer_id seq description customer_value domain designer involves_other planned_version remark version created_at updated_at'.split())),
    'versions': Source('Version', 'versions', '历史版本', tuple('id version_no title description release_url released_at'.split())),
    'iterations': Source('Iteration', 'iterations', '历史迭代', tuple('id name goal start_date end_date status owner'.split())),
    'annual_iterations': Source('AnnualIteration', 'iterations', '年度月度迭代', tuple('id year month name owner owner_user_id status goal created_at updated_at'.split())),
    'iteration_product_requirements': Source('IterationProductRequirement', 'iterations', '产品需求SR', tuple('id iteration_id project_id seq req_no req_url title planned_version target_version_id priority feature feature_fo feature_fo_user_id feature_se feature_se_user_id feature_tfo feature_tfo_user_id code_areas progress_walkthrough progress_reverse progress_domain progress_coding progress_joint_debug progress_clarify progress_test_result estimated_loc actual_loc actual_effort key_risks version created_at updated_at'.split())),
    'iteration_requirements': Source('IterationRequirement', 'iterations', '领域需求SR/AR与开发进展', tuple('id iteration_id project_id seq req_no ar_no ar_key req_url title owner owner_user_id owner_group group_id priority planned_version target_version_id progress_walkthrough progress_reverse progress_stc progress_coding progress_bbit progress_clarify merge_links code_volume self_test_case_count post_test_issue_count remark version created_at updated_at'.split())),
    'iteration_requirement_links': Source('IterationRequirementLink', 'iterations', '产品领域需求关联', tuple('id product_req_id domain_req_id remark created_at'.split())),
    'roadmap_projects': Source('RoadmapProject', 'versions', '项目', tuple('id name description year granularity sort_order is_active created_at updated_at'.split())),
    'roadmap_phases': Source('RoadmapPhase', 'versions', '路线图阶段', tuple('id project_id name color start_year start_month end_year end_month goal core_products scenarios sort_order version'.split())),
    'roadmap_milestones': Source('RoadmapMilestone', 'versions', '项目里程碑', tuple('id project_id year month title description sort_order'.split())),
    'major_versions': Source('MajorVersion', 'versions', '大版本计划', tuple('id project_id version_no title description range_start range_end actual_release_date line branch_name branched_at sort_order created_at updated_at'.split())),
    'release_versions': Source('ReleaseVersion', 'versions', '发布版本计划', tuple('id major_version_id version_no title description planned_date actual_release_date sort_order created_at updated_at'.split())),
    'iteration_versions': Source('IterationVersion', 'versions', '迭代构建B版本', tuple('id release_version_id major_version_id version_no title planned_date actual_release_date sort_order created_at'.split())),
    'debug_versions': Source('DebugVersion', 'versions', '现场调试版本', tuple('id version_no baseline_version target_customer_id planned_release_date release_date merge_offline_cluster merge_online_flow merge_offline_analysis selfcheck_archive sort_order version created_at updated_at'.split())),
    'debug_demands': Source('DebugDemand', 'versions', '调试诉求', tuple('id seq demand problem_solved feature battlefields_json expected_time actual_version sort_order version created_at updated_at'.split())),
    'debug_version_recipients': Source('DebugVersionRecipient', 'versions', '调试版本接收人', tuple('id debug_version_id name role received sort_order created_at updated_at'.split())),
    'stakeholder_project_contacts': Source('StakeholderProjectContact', 'people', '项目干系人', tuple('id sort_order col1 col2 created_at updated_at'.split())),
    'stakeholder_battlefields': Source('StakeholderBattlefield', 'people', '客户战场干系人', tuple('id sort_order battlefield customer_id region service contact1 apps contact2 created_at updated_at'.split())),
    'stakeholder_feature_owners': Source('StakeholderFeatureOwner', 'people', '特性责任人FO/SE/TFO', tuple('id key_feature_id project_id fo se tfo remark sort_order created_at updated_at'.split())),
    'project_formation_image': Source('ProjectFormationImage', 'people', '项目阵型图片', tuple('id image_name updated_at'.split())),
    'project_formation_members': Source('ProjectFormationMember', 'people', '项目阵型成员', tuple('id sort_order user_id name emp_no pl_group role special_attach allocation remark created_at updated_at'.split())),
    'resource_groups': Source('ResourceGroup', 'people', '组织和领域', tuple('id code name kind parent_id leader_id sort_order is_active remark created_at updated_at'.split())),
    'users': Source('User', 'people', '人员', tuple('id username full_name emp_no role auth_provider is_active can_login group_id job_title created_at'.split())),
    'handbook_categories': Source('HandbookCategory', 'handbook', '一本通分类', tuple('id name sort_order created_at'.split())),
    'handbook_items': Source('HandbookItem', 'handbook', '一本通文档与附件', tuple('id category_id title kind url file_name file_size description owner owner_user_id sort_order created_at updated_at'.split())),
    'specials': Source('Special', 'specials', '专项和攻关', tuple('id slug kind name owner owner_user_id sort_order is_active email_to email_cc email_subject_tpl created_at updated_at'.split())),
    'special_contents': Source('SpecialContent', 'specials', '专项完整分段与富文本进展', tuple('id special_id goal progress_summary help_request panorama_image_name milestones_json formation_json extra_grids_json section_order_json section_config_json overview_light version updated_at'.split())),
    'special_tasks': Source('SpecialTask', 'specials', '专项事务和工作量', tuple('id special_id seq content progress workload owner owner_user_id planned_close_date status sort_order created_at updated_at'.split())),
    'special_risks': Source('SpecialRisk', 'specials', '专项风险', tuple('id special_id seq content progress owner owner_user_id planned_close_date status sort_order created_at updated_at'.split())),
    'special_templates': Source('SpecialTemplate', 'specials', '专项版式模板', tuple('id name kind description layout_json is_active sort_order created_at updated_at'.split())),
    'domain_contents': Source('DomainContent', 'domains', '领域当前进展', tuple('id group_id recent_work risks_json version created_at updated_at'.split())),
    'domain_hidden': Source('DomainHidden', 'domains', '领域展示设置', tuple('id group_id created_at'.split())),
    'domain_risks': Source('DomainRisk', 'domains', '领域风险', tuple('id seq content priority risk_level progress domain_id owner_id planned_close_date status sort_order version created_at updated_at'.split())),
    'domain_legacy_issues': Source('DomainLegacyIssue', 'domains', '领域遗留问题', tuple('id seq title status owner_id reporter_id confirmer_id participants_json domain_id planned_date priority progress remark sort_order version created_at updated_at'.split())),
    'domain_issue_targets': Source('DomainIssueTarget', 'domains', '领域问题单目标', tuple('id group_id project target_total target_score remark updated_at'.split())),
    'business_trips': Source('BusinessTrip', 'people', '出差与客户支撑工作量', tuple('id user_id customer_id project_id support_mode man_days location purpose start_date end_date cancelled remark sort_order version created_at updated_at'.split())),
    'issue_report_daily': Source('IssueReportDaily', 'issues', '历史Excel问题单日统计', tuple('id date file_name total by_group_json by_severity_json ingested_at'.split())),
    'issue_snapshots': Source('IssueSnapshot', 'issues', '问题单采集快照', tuple('id project snapshot_date total source created_at'.split())),
    'issue_snapshot_stats': Source('IssueSnapshotStat', 'issues', '问题单分组和DI统计', tuple('id snapshot_id dimension dim_key count score'.split())),
    'issue_tracks': Source('IssueTrack', 'issues', '问题单合入版本和人工进展', tuple('id project issue_id owner_group merge_status progress plan_version plan_version_id merged_build merged_build_id updated_by version created_at updated_at'.split())),
    'issue_snapshot_flows': Source('IssueSnapshotFlow', 'issues', '已保存的问题单新增解决差分', tuple('id snapshot_id project snapshot_date prev_date is_baseline created_count resolved_count created_ids_json resolved_ids_json computed_at'.split())),
    'issue_collect_logs': Source('IssueCollectLog', 'issues', '问题单采集日志', tuple('id project source ok total duration_ms error started_at finished_at'.split())),
    'field_revisions': Source('FieldRevision', 'history', '字段修订历史', tuple('id entity entity_id scope_key entity_title field old_value new_value action user_id username created_at'.split())),
    'page_snapshots': Source('PageSnapshot', 'history', '整页历史存档', tuple('id kind ref_id label title payload_json reason created_by created_at'.split())),
    'wbs_plans': Source('WbsPlan', 'wbs', 'WBS计划', tuple('id name kind special_id machine_status_id owner_user_id owner description sort_order version tree_version created_at updated_at'.split())),
    'wbs_items': Source('WbsItem', 'wbs', 'WBS任务与当前进展', tuple('id plan_id parent_id name deliverable current_progress issues_risks_json dod predecessor predecessor_ids owner_user_id owner group_id owner_group planned_start planned_end man_days status progress_pct remark sort_order version created_at updated_at'.split())),
    'notifications': Source('Notification', 'notifications', '我的通知与广播', tuple('id recipient_id actor_id kind title body link source_type source_id is_read created_at read_at'.split()), scope='notifications'),
    'notification_reads': Source('NotificationRead', 'notifications', '我的通知已读记录', tuple('id notification_id user_id read_at'.split()), scope='user_id'),
    'subscriptions': Source('Subscription', 'notifications', '我的订阅', tuple('id user_id source_type source_id events created_at'.split()), scope='user_id'),
    'operation_logs': Source('OperationLog', 'audit', '操作日志', tuple('id created_at user_id username action target target_id detail ip user_agent'.split()), admin=True),
}

