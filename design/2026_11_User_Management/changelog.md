# Highlights

- UI pages are deferred to a second round that starts only after column/field sign-off; this round is API + DB ([details](#defer-ui-work-to-a-second-round)) [ui, scope, omission, hil]
- No `login_access` table is created; `submit_nodes.group_id` stays as the login-access mechanism ([details](#keep-submit_nodes-instead-of-adding-login_access)) [schema, login-access, deviation, hil]
- The `/managed/*` sync endpoints are kept and now sync the direct user members of a group ([details](#keep-managed-sync-endpoints-on-group_members)) [api, managed-sync, schema, addition, hil]
- The existing `groups` table is altered in place rather than replaced, so ids, names and unix_gids survive ([details](#alter-groups-in-place)) [schema, migration, clarification, hil]
- Foreign-key columns use the repo's `_id` suffix: `owner_group_id`, `pi_group_id`, `project_group_id` ([details](#foreign-key-column-naming)) [schema, naming, clarification, autonomous]
- The design names the project member group both `project_group` and `member_group`; `project_group_id` is used ([details](#project_group-vs-member_group)) [schema, design-issue, autonomous]
- Effective membership is materialized one row per (group, user, path); each membership write updates only the paths through the edge it adds or removes, under an advisory lock ([details](#materialize-effective-membership-per-path)) [schema, membership, performance, addition, hil]
- `audit_log.group_id` is nullable and every entry names the row it is about in `entity` (table name) and `entity_id` columns ([details](#audit-log-targets-outside-groups)) [schema, audit, clarification, hil]
- Audit log append-only-ness is enforced by the application (no update/delete routes), not by a database trigger ([details](#append-only-audit-log-enforced-in-app)) [audit, clarification, autonomous]
- The design contradicts itself on who edits a group description; only staff can ([details](#group-description-edit-permission)) [permissions, groups, design-issue, hil]
- Membership routes move from `/groups/{id}/users` to a `/groups/{id}/members` family that handles user and group members ([details](#replace-groupsidusers-routes-with-members-routes)) [api, groups, clarification, hil]
- Generated groups are labelled "<project name> PIs" / "Managers" / "Members" for a project and "<display name> Owners" / "Managers" for a group's administrators, and get no `unix_name` or `unix_gid` ([details](#generated-groups-are-labelled-not-named)) [groups, naming, addition, hil]
- A group's `name` becomes an optional `unix_name`, and a required free-text `display_name` labels the group everywhere; responses still carry `name`, repeating `unix_name`, for older clients ([details](#groups-have-a-display_name-and-an-optional-unix_name)) [schema, api, groups, clarification, hil]
- Around that rename: `name` still filters and orders `/groups`, request bodies take only `unix_name` and `display_name`, a `unix_gid` needs a `unix_name`, existing groups keep their name as both, and the downgrade names groups without a `unix_name` `group <id>` ([details](#compatibility-and-constraints-of-the-unix_name-rename)) [schema, api, migration, groups, addition, autonomous]
- The data migration maps every existing project and membership automatically; the "by hand" mappings the design mentions are not done ([details](#automatic-data-migration)) [migration, clarification, hil]
- A `/unix_groups` export endpoint lists each unix group with its effective member usernames ([details](#unix-groups-export-endpoint)) [api, unix-groups, addition, autonomous]
- Non-staff users listing groups only see groups they can administer ([details](#non-staff-group-listing)) [api, permissions, clarification, autonomous]
- `RoleEnum` and `primary_project_role` are removed; PIs are managed through staff-only `/projects/{id}/pis` routes ([details](#remove-roleenum-and-add-project-pi-routes)) [api, projects, clarification, autonomous]
- The baseline trigger that auto-assigns a `unix_gid` to every new group is dropped, so a null `unix_gid` means "no unix group" and generated pi/managers/owners groups are not unix groups ([details](#drop-automatic-unix_gid-allocation)) [schema, unix-groups, deviation, hil]
- `check_user_in_project_for_note` is rewritten to test effective membership of the project group instead of reading the dropped `user_projects` table ([details](#note-trigger-reads-group-membership)) [schema, migration, notes, addition, autonomous]
- Group deletion records cleared owner references as `owner_group_changed`, not `metadata_changed` ([details](#owner-references-cleared-by-deletion-use-owner_group_changed)) [audit, groups, clarification, autonomous]
- `GET /groups` answers an anonymous caller with 403, as it did when the router was admin-only, not 401 ([details](#get-groups-keeps-403-for-anonymous-callers)) [api, permissions, clarification, autonomous]
- `joined_projects` rows carry `direct`, and for users with access only through another group `created_at` and `updated_at` are NULL, so those schema fields are optional ([details](#joined_projects-membership-columns-are-nullable)) [schema, views, clarification, autonomous]
- `create_project_groups` also points the project at the groups it creates ([details](#create_project_groups-sets-the-project-columns)) [projects, services, clarification, autonomous]
- The migration puts every `user_projects` row (PIs included) in the project group and `projects.pi` in the pi group only when it names an existing user ([details](#migration-mapping-details)) [migration, clarification, autonomous]
- Parts of the wave 2 work were done early where wave 1 code would not import or run without them ([details](#wave-2-behaviour-pulled-forward)) [api, scope, addition, autonomous]
- `AuditLog` has Get and Post placeholder schemas but no Patch, because the log is append-only ([details](#auditlog-has-no-patch-schema)) [audit, schema, omission, autonomous]
- `GET /groups/{id}/member_of` paths run from the containing group down to the group, matching effective-membership paths ([details](#member_of-path-orientation)) [api, groups, clarification, autonomous]
- Design inconsistency: the design says a null `unix_gid` means no unix group, but the existing database assigns one on insert ([details](#design-inconsistency-unix_gid-null-vs-automatic-allocation)) [schema, design-issue, autonomous]
- `GET /users/{id}/audit_log` and `GET /groups/{id}/audit_log` answer 404 for an unknown user or group, and deleted groups stay readable ([details](#per-group-and-per-user-log-routes-404-on-unknown-ids)) [api, audit, clarification, autonomous]
- `AuditLogGet` gains nested `actor`, `member_user` and `member_group` next to the flat ids, through read-only relationships on `AuditLog` ([details](#auditlogget-nests-actor-member-user-and-member-group)) [audit, schema, addition, autonomous]
- `GET /groups/{id}/access` rows also carry the referenced `group_id`, and a project reached as both pi group and project group appears as two rows ([details](#access-summary-shape)) [api, groups, clarification, autonomous]
- `/unix_groups` skips members without a username ([details](#unix-group-member-rules)) [api, unix-groups, clarification, autonomous]
- Submit node changes are logged with the node's group in `group_id`, only fields whose value changed, and `PUT` answers an unknown id with 404 ([details](#submit-node-audit)) [audit, submit-nodes, clarification, autonomous]
- The query parser now parses ISO 8601 timestamps and a malformed filter is a 400 instead of a 500, on every list route ([details](#query-parser-timestamps-and-400-on-bad-filters)) [api, query-parser, error-handling, addition, autonomous]
- `POST /projects` with only `pi_group_id` creates the managers and project groups around it; with only `project_group_id` it is refused with 400 ([details](#post-projects-with-one-group-supplied)) [projects, groups, deviation, hil]
- Project viewing (`GET /projects/{id}`, `/users`, `/pis`) is allowed to staff, pi-group effective members and project-group administrators through a dependency local to `projects.py` ([details](#project-view-rule)) [permissions, projects, addition, autonomous]
- A PUT on a project by a non-staff PI that names `pi_group_id`, `project_group_id`, `accounting_group`, `staff1`, `staff2` or `ticket` is refused even when the value is unchanged ([details](#pi-put-field-restriction)) [permissions, projects, clarification, hil]
- `DELETE /projects/{id}/users/{uid}` and `/pis/{uid}` answer 404 and name the groups through which a non-direct member still has access ([details](#removal-404-names-the-access-path)) [api, projects, clarification, autonomous]
- Every change of `users.primary_project_id` (user create, `PATCH /users`, form approval, managed sync) is audited on the user's row ([details](#primary-project-changes-are-audited)) [audit, users, addition, autonomous]
- `PATCH /users/{id}` accepts `primary_project_id` from staff (null clears it) and ignores it from a user editing themselves ([details](#patch-users-primary_project_id)) [api, users, clarification, autonomous]
- A managed project sync clears the primary project of a listed user whose entry says `is_primary: false` when that project is currently their primary ([details](#managed-sync-with-is-primary-false-clears-the-primary)) [managed-sync, users, clarification, hil]
- `PUT /managed/{m}/groups/{id}/users` returns the group's direct `group_members_view` rows, and a project sync on a project without a project group is 404 ([details](#managed-sync-responses)) [managed-sync, api, clarification, autonomous]
- `PATCH /users/{id}/projects/{id}` and `PATCH /users/{id}/groups/{id}` tests were deleted with `test_user_membership_patch.py`; the group route `PATCH /groups/{id}/members/users/{id}` was removed later with per-membership `managed_by` ([details](#membership-patch-tests-removed)) [tests, omission, autonomous]
- Test helpers `audit_rows`, `db_rows`, `plain_user_factory` and `client_as` live in `conftest.py` and audit assertions only look at entries written since the test began ([details](#test-helpers-and-audit-assertions)) [tests, addition, autonomous]
- Non-staff viewers who can load a group page get `canAdminister=true` on the members panel, because the API only lets staff and owners load it ([details](#canadminister-for-non-staff)) [ui, permissions, clarification, autonomous]
- The members table links to `/users/edit` only for staff, since user pages are not open to group owners ([details](#user-links-in-members-table-are-staff-only)) [ui, permissions, clarification, autonomous]
- The groups layout no longer has an "Add Group" button for everyone; "Create Group" and "Show deleted" render in the list view for staff only ([details](#create-and-show-deleted-controls-live-in-the-list-view)) [ui, groups, clarification, autonomous]
- Owner and group cells in the lists show "Group {id}" links because list rows carry ids only; no extra name lookups ([details](#group-cells-show-ids-not-names)) [ui, lists, omission, autonomous]
- Audit log Group column shows "Group {id}" since `AuditLogGet` nests actor, member user and member group but not the group ([details](#audit-log-group-column-shows-ids)) [ui, audit, omission, autonomous]
- Audit log filters apply on a Search button, not per keystroke ([details](#audit-filters-apply-on-search)) [ui, audit, addition, autonomous]
- `GroupAutocomplete` gained an optional `label` prop; new `src/utils/fetchList.ts` holds shared fetch helpers ([details](#shared-helpers-and-label-prop)) [ui, addition, autonomous]
- A deleted group hides the Members panel; it still shows Member of, Access and History ([details](#deleted-group-page)) [ui, groups, clarification, autonomous]
- No alert key was added; `ADD_MEMBER_SUCCESS` and `REMOVE_MEMBER_SUCCESS` are used for both user and group members ([details](#alerts)) [ui, clarification, autonomous]
- ProjectForm's PI/Project group pickers are local GenericAutocompletes, non-staff get the staff-only inputs disabled and left out of the PUT body, and the project page's group chips carry static labels rather than fetched names ([details](#group-pickers-on-projectform)) [ui, projects, permissions, clarification, autonomous]
- The project members table merges the group members route with the project users route by user id; ProjectUserTable is replaced by ProjectMembersTable and ProjectPiTable, and a 403 on the project page shows a message instead of crashing ([details](#members-and-pi-tables)) [ui, projects, clarification, autonomous]
- UserForm's primary project is an optional staff-only field; ProjectAutocomplete gained label/helperText props for it ([details](#primary-project-on-userform)) [ui, users, clarification, autonomous]
- A user's project row shows "via group" instead of Remove when access is indirect, the groups table uses MembershipPaths, and the email PI filter sends is_pi ([details](#user-tables)) [ui, users, clarification, autonomous]
- Every members table lists member groups as well as users and adds either kind; the project routes gained `/groups` and `/pi_groups` for the project group's and pi group's member groups ([details](#member-groups-on-every-members-table)) [api, ui, projects, membership, addition, hil]
- Expiry (`expires_at` on groups and projects) and data access (`backing_stores`, `data_access`, their routes and pages) are left out of this update, and project deletion is a hard delete again ([details](#expiry-and-data-access-are-left-out-of-this-update)) [schema, api, ui, data-access, projects, omission, hil]
- `managed_by` is a column of `groups`, not of `group_members`: a managed sync claims the group and replaces all of its direct user members ([details](#managed_by-moves-from-memberships-to-groups)) [schema, api, managed-sync, migration, ui, deviation, hil]
- Review fixes: submit nodes must point at a live group, primary-project audit rows name the user as member, `PUT /groups/{id}` refuses `managed_by: null`, and the PI table reads member groups through `/projects/{id}/pi_groups` ([details](#review-fixes-after-the-managed_by-move)) [api, ui, audit, submit-nodes, addition, autonomous]
- Staff can view the site as another user through `POST /impersonate/{user_id}` and `/impersonate/stop`, only when the API runs with `ALLOW_IMPERSONATE=true`; writes are allowed and audited as the viewed user, naming the staff member in `details` ([details](#staff-can-view-the-site-as-another-user)) [auth, api, ui, addition, hil]
- PIs and group owners list every user and group to pick members from; of any other user, non-staff see only `id`, `name`, `netid` and `email1`, in every response and filter ([details](#pis-and-group-owners-can-look-up-every-user-and-group)) [api, ui, groups, users, security, deviation, hil]
- A non-staff group administrator's group page has no Details tab; links into a group send them to Members ([details](#no-details-tab-for-non-staff-group-administrators)) [ui, groups, permissions, clarification, hil]
- Linked name cells put the link icon before the name in one column; a user's projects table links only the projects they are a PI of, and their groups table links the groups they own, with a sortable Owner check from the new `user_groups_view.is_owner` ([details](#link-icons-lead-the-name-and-follow-the-view-rule)) [ui, schema, users, projects, clarification, hil]
- The migration gives the pi, managers and project groups it generates a description naming their project ([details](#generated-project-groups-get-a-description-naming-the-project)) [migration, groups, projects, clarification, hil]
- Every row the API inserts, updates or deletes outside the group tables is logged automatically as `row_created`, `metadata_changed` or `row_deleted`, with the impersonating staff member or API token in `details`, and logins, logouts and impersonation are logged too ([details](#every-write-is-audited-automatically)) [audit, schema, auth, addition, hil]
- Automatic entries skip `created_at`/`updated_at`, redact the token hash, put changes to a user's row on that user's own log, and show a group deletion's consequences on the group's history ([details](#what-automatic-audit-entries-record)) [audit, users, groups, clarification, autonomous]
- Bulk ORM `UPDATE`/`DELETE` statements on tracked tables are refused, and the routes that used them now change rows through the session ([details](#bulk-writes-are-refused-so-nothing-skips-the-log)) [audit, api, projects, addition, autonomous]
- Rows the database removes or changes by itself through foreign key cascades are not logged ([details](#database-cascades-are-not-logged)) [audit, schema, omission, autonomous]
- Group owners add and remove users only; adding or removing a member group is staff-only on every route, and non-staff `GET /groups` lists only the groups they administer again ([details](#owners-manage-users-staff-manage-member-groups)) [api, ui, groups, membership, permissions, deviation, hil]
- A project's groups fall into sub-groups, collaborations and access groups, read through `GET /projects/{id}/sub_groups`, `/collaborations` and the staff-only `/access_groups`, and shown as three tables on the project's Access page ([details](#project-sub-groups-collaborations-and-access-groups)) [api, ui, projects, groups, addition, hil]
- Sub-groups leave out the project's pi group and anything reached only through it, and access groups leave out the project's own groups ([details](#what-the-three-project-tables-leave-out)) [api, projects, groups, clarification, autonomous]
- `GroupGet` carries `owner_group_name`, and the groups list names each owner (cut to 10 characters) and no longer shows the GID ([details](#groups-list-names-owners-and-drops-the-gid)) [api, ui, groups, lists, addition, hil]
- Projects, groups and users each get a read-only Details page as their landing page; the old details form moves to a Metadata page, and each Details heading links to the page that edits that part ([details](#read-only-details-pages-and-metadata-pages)) [ui, projects, groups, users, addition, hil]
- A Members page is the direct members only, with separate Groups (staff only) and Users tables; the old "Members → Users" pages redirect to Details, which holds the flat users table ([details](#members-pages-split-groups-and-users)) [ui, projects, groups, membership, clarification, hil]
- Only staff make a project someone's primary project, through the existing `PATCH /users/{id}`, and that changes no membership ([details](#primary-project-star-stays-staff-only)) [api, ui, users, projects, clarification, hil]
- A Details page section whose tables are all empty is hidden ([details](#empty-details-sections-are-hidden)) [ui, addition, hil]
- `GET /projects` lists the projects a non-staff user manages, and the non-staff nav shows Projects to managers in place of Groups ([details](#managers-get-projects-instead-of-groups)) [api, ui, projects, permissions, addition, hil]
- A project's `pi_group_id` and `project_group_id` are set when it is created and never change: `PUT /projects/{id}` rejects them with 422 for everyone, staff included ([details](#project-group-pointers-never-change)) [api, ui, projects, groups, deviation, hil]
- `POST /projects/{id}/sub_groups` and `/collaborations` create a group owned by the project's managers group, a sub-group also joining the project group, with optional initial users and groups; `GET /collaborations` no longer lists sub-groups ([details](#create-sub-groups-and-collaborations-under-a-project)) [api, ui, projects, groups, addition, hil]
- The create routes are staff only, take the `POST /groups` unix fields, add repeated ids once, and fail whole if any member cannot be added ([details](#project-sub-group-and-collaboration-create-details)) [api, projects, groups, permissions, clarification, autonomous]
- `DELETE /groups/{id}/members/users/{user_id}/recursive` removes a user from a group and from every group inside it that the caller administers, and reports any access the user keeps ([details](#recursive-user-removal)) [api, membership, permissions, addition, hil]
- Recursive removal answers 403 when the user is only in groups the caller does not administer, 404 when they are in none, and for staff also removes a PI from the project's pi group ([details](#recursive-removal-edge-cases)) [api, membership, permissions, clarification, hil]
- `PUT /projects/{id}/sub_groups/{group_id}` and `/collaborations/{group_id}` make an existing group with no owner a sub-group (managers own it, it joins the project group) or a collaboration (managers own it) ([details](#make-an-existing-group-a-sub-group-or-collaboration)) [api, projects, groups, addition, hil]
- Making an existing group part of a project is staff only, keeps an existing direct membership, and refuses a collaboration that is already in the project group ([details](#adopting-existing-groups-edge-cases)) [api, projects, groups, permissions, clarification, autonomous]
- The project Access page's dialogs, one for sub-groups and one for collaborations, open on an "Existing group" tab that calls the new PUT routes, with a "New group" tab beside it; the picker lists only groups with no owner ([details](#existing-group-in-the-create-project-group-dialog)) [ui, projects, groups, addition, hil]
- A group's Members page lists every user in the group, also those there only through a member group, with an Access column and the remove-from-member-groups-too menu, as the project's Members page already did ([details](#group-members-page-matches-the-project-members-page)) [ui, groups, membership, deviation, hil]
- The project and group Members pages page their tables 10 rows at a time, and a highlighted user (`?user=N`) opens on their page ([details](#members-pages-are-paged)) [ui, groups, projects, lists, addition, hil]
- A `unix_name` must now start with a letter or underscore, so an empty name or a leading digit or hyphen is refused with 422 ([details](#unix-names-must-start-with-a-letter-or-underscore)) [api, groups, validation, deviation, hil]
- Staff can still adopt a group that sits inside the project's PI or managers group, which would let managers grow those groups; accepted as unlikely ([details](#adopting-a-group-inside-the-pi-or-managers-group-is-allowed)) [api, projects, permissions, design-issue, hil]
- On the Members pages the bulk "New group" dialog closes after a group is created, and "Remove from X" in a user's remove menu acts without a confirmation; both accepted as they are ([details](#members-page-dialog-behaviours-accepted-as-is)) [ui, membership, clarification, hil]
- `POST /groups/compare` splits the users of two sets into only-left, both and only-right, so staff can see who adding a group brings into a project ([details](#compare-groups-endpoint)) [api, groups, membership, addition, hil]
- A compare set is any mix of `group_ids` (effective members, or with `direct` only users added to the groups themselves) and `user_ids`; staff and callers who administer every group named may compare; 404 for an unknown or deleted group or unknown user; users come back as id, name, netid and email1 ([details](#compare-groups-request-and-permission-details)) [api, groups, permissions, clarification, autonomous]
- The add sub-group / collaboration dialog compares the group, or the users picked for a new one, with the project's members: a sub-group lists who would newly become a member, a collaboration warns when everyone is already a member ([details](#add-project-group-dialog-checks-project-membership)) [ui, projects, groups, membership, addition, hil]
- Those notices are inline alerts that never block adding the group, and a collaboration that brings some outsiders gets an info line with the counts ([details](#project-membership-notices-do-not-block)) [ui, projects, membership, clarification, autonomous]
- The project Access page puts a warning icon beside a sub-group with users who are not direct project members, and beside a collaboration whose users are all project members; hovering shows who, clicking opens a dialog to fix it ([details](#access-page-warns-about-sub-groups-and-collaborations)) [ui, projects, groups, membership, addition, hil]
- "Not directly in the project group" is read literally, so PIs, who are in the project through the PI group, are flagged in a sub-group too; the fixes are built from existing membership routes and limited by who may use them ([details](#access-page-warning-rules-and-fix-limits)) [ui, projects, membership, permissions, clarification, autonomous]
- Every group the API returns carries `member_count`, its distinct effective members, shown as a Members column on the Groups list and the Access page's Sub-Groups and Collaborations tables ([details](#groups-carry-a-member-count)) [api, ui, membership, addition, hil]
- Bulk membership changes (managed sync, project PIs and sub-group members at creation, group deletion) run as a fixed number of statements instead of a dozen or more per user ([details](#set-based-bulk-membership-changes)) [api, membership, performance, addition, hil]
- Hot read paths stop loading relationships they discard, and the compare request and user lookup are capped ([details](#lighter-loads-on-hot-paths)) [api, performance, permissions, addition, hil]
- `audit_log` gains partial indexes on `member_group_id` and `caused_by`, which a group's history filters on ([details](#audit-log-indexes-for-group-history)) [api, audit, performance, addition, hil]
- The proposed `EXISTS` rewrite of `joined_projects`, `pi_projects` and `user_submit_nodes` was measured and not shipped ([details](#membership-view-rewrite-not-shipped)) [api, performance, views, omission, autonomous]

# Detailed

## Defer UI work to a second round

**Design says:** The "UI details" section specifies the project page, basic access management pages and group page.

**What was done:** This round implements only the data model, migration, services and API. UI work starts after the API lands and the user signs off on proposed columns and fields.

**Decided by:** HIL (user). Asked "How much of the design should this round cover?"; the user chose "API + DB now, UI after sign-off".

**Why:** The UI depends on the API shape, and the user's standing guidance is to get sign-off on UI columns/fields before building them.

**Impact:** The "UI details" section is unimplemented until the second round. The API is built so each page described there has the endpoints it needs.

**Tags:** [ui, scope, omission, hil]

## Keep submit_nodes instead of adding login_access

**Design says:** "Login access" defines `login_access(login_node, group)` with `(login_node, group)` unique.

**What was done:** No `login_nodes` or `login_access` tables are created. `submit_nodes` keeps its `group_id`; the effective members of that group are the users who can log in. Group deletion sets `submit_nodes.group_id` to null, which is what the design asks for `login_access.group`.

**Decided by:** HIL (user). Asked how `login_node`/`login_access` should map onto `submit_nodes`; the user replied "I never intended a login_access table. Please keep submit_node tables as is."

**Why:** The user says the login-access section of the design was not intended as a new table.

**Impact:** The design's "Login access" section should be read as describing `submit_nodes`. One submit node maps to one group, so a node cannot grant access to several groups without a wrapper group.

**Tags:** [schema, login-access, deviation, hil]

## Keep managed sync endpoints on group_members

**Design says:** Silent on the `/managed/manifest` and `/managed/morgridge-ad` sync endpoints, which today replace `user_projects`/`user_groups` rows tagged with `managed_by`.

**What was done:** `PUT /managed/{manager}/groups/{id}/users` replaces the direct user members of that group. `PUT /managed/{manager}/projects/{id}/users` does the same for the project's `project_group`; an entry with `is_primary: true` also sets `users.primary_project_id`. Which system owns a group's membership is `groups.managed_by` (originally a column of `group_members`; see "managed_by moves from memberships to groups").

**Decided by:** HIL (user). Asked what should happen to the managed endpoints; the user chose "Keep them, syncing group members".

**Why:** External systems (manifest, Morgridge AD) already call these endpoints.

**Impact:** Managed rows are direct memberships like any other; effective membership and audit logging apply to them.

**Tags:** [api, managed-sync, schema, addition, hil]

## Alter groups in place

**Design says:** "Changes to existing tables" lists `Group` under both "Tables replaced ... Removed" and "Tables Created".

**What was done:** The migration alters `groups` in place: adds `owner_group_id`, `description`, `managed_by`, `deleted_at`, `created_at`, `updated_at`; drops `point_of_contact` and `has_groupdir`. Group ids, names and unix_gids are unchanged.

**Decided by:** HIL (user). Asked whether to alter in place or re-key; the user chose "Alter in place".

**Why:** `submit_nodes.group_id` and external consumers reference existing ids and unix_gids.

**Impact:** `point_of_contact` and `has_groupdir` disappear from the API. Anything that used `has_groupdir` to mean "has a group directory" should use a `data_access` entry instead.

**Tags:** [schema, migration, clarification, hil]

## Foreign-key column naming

**Design says:** Uses `owner_group`, `pi_group`, `project_group` and `group` as column names.

**What was done:** Columns are `groups.owner_group_id`, `projects.pi_group_id`, `projects.project_group_id`. API fields use the same names.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Every existing FK column in the schema ends in `_id` (`college_and_department_id`, `group_id`, `fos_id`).

**Impact:** Naming only. Reviewers reading the design should map `owner_group` → `owner_group_id`, etc.

**Tags:** [schema, naming, clarification, autonomous]

## project_group vs member_group

**Design says:** "Project" defines `project_group: group.id`; "Changes to existing tables" says "Project: pi turns into pi_group, add member_group".

**What was done:** The column is `project_group_id`. There is no `member_group`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** `project_group` is the name used throughout the Project section and its diagram; `member_group` appears once.

**Impact:** None beyond naming. The design doc should be corrected.

**Tags:** [schema, design-issue, autonomous]

## Materialize effective membership per path

**Design says:** "The application stores effective membership in a materialized table. Every membership change recomputes it in the same transaction." The UI section wants a column showing `direct` or the group path(s) that grant access.

**What was done:** `group_effective_members(group_id, user_id, path integer[])` holds one row per distinct path from a group to a user; direct membership is `path = ARRAY[group_id]`. Every membership or ownership write takes `pg_advisory_xact_lock` on a fixed key, runs the cycle checks, applies the change, and in the same transaction changes only the rows for paths through the edge:
- User added to a group: one row for each path that ends at the group (the group itself and every path from an ancestor down to it).
- User removed: their rows whose path ends at the group.
- Group added: every path to the parent joined to every path from the child down to a group holding a user directly, skipping any join that would repeat a group.
- Group removed: the rows whose path steps from the parent straight to the child.
- Group deleted: the rows whose path contains it.

The `DISTINCT (group_id, user_id)` projection is the flat effective set. A GIN index on `path` serves the deletes, and a check keeps `path[1] = group_id`. The full rewrite (`recompute_effective_membership`, one recursive CTE) stays as the definition: the migration fills the table with it, and `TestIncrementalPaths` compares the table with it after each of 120 random adds, removes and a deletion.

**Decided by:** Materializing per path: Autonomous (Claude). Updating per edge: HIL (user), 2026-12-03, after review found that a managed sync of N users rewrote the whole table N times while holding the lock: "take the recompute approach. The full rebuild was stupid." Claude's own choice, the user informed in chat: one global lock rather than per-group locks.

**Why:** Storing paths makes the "how does this user have access" column a read of the table instead of a recursive query per page load. Updating per edge keeps the lock held only for the rows a write changes; the single lock stays because per-group locks would let two concurrent group adds with disjoint ancestors both pass the cycle check and close a loop.

**Alternatives considered:** Rewriting the whole table on every write (the first implementation; replaced on the user's decision); per-group locks (rejected for the cycle race above); computing paths at read time (recursive query per page view).

**Impact:** A membership write costs in proportion to the paths through the changed edge, not the table size. Anything that writes `group_members` outside `services.membership` would leave the table stale; the module is the only writer.

**Tags:** [schema, membership, performance, addition, hil]

## Audit log targets outside groups

**Design says:** The audit log schema has `group_id: group.id` (not null) but "Logged changes" includes project metadata, quotas and access entry groups, which have no group.

**What was done:** `audit_log.group_id` is nullable. Every entry names the row it is about in two indexed columns, `entity` (the table name: `groups`, `projects`, `submit_nodes`, `users`, ...) and `entity_id` (its primary key as text), and `details` for `metadata_changed` is `{"changes": {"field": {"old": ..., "new": ...}}}`. Group-related entries still fill `group_id`, and entries about a group have `entity` `groups`.

**Decided by:** HIL (user). Nullable `group_id` with the target in `details` was confirmed on 2026-11-03 ("Okay"). Moving the target out of `details` into the `entity` and `entity_id` columns was part of the automatic tracking proposal the user approved on 2026-12-02 ("Yes I prefer that idea"); see [Every write is audited automatically](#every-write-is-audited-automatically).

**Why:** A not-null `group_id` cannot hold a project metadata change. Once every table is logged, the target needs a column of its own so "everything that happened to project 12" is an indexed lookup.

**Impact:** Query `WHERE entity = 'projects' AND entity_id = '12'`. `entity_id` is text so composite keys fit (joined with commas). The columns were added to the uncommitted migration `c5e1a7d39f20`, not a new one.

**Tags:** [schema, audit, clarification, hil]

## Append-only audit log enforced in app

**Design says:** "Every change writes an append-only audit log entry".

**What was done:** There are no update or delete routes for `audit_log` and the service only inserts. No database trigger blocks updates or deletes.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** `actor_id` and `member_user_id` are `ON DELETE SET NULL`, which is an update the database performs when a user is deleted; a blanket block-update trigger would break user deletion.

**Impact:** A database superuser or a script can still alter rows. A trigger that blocks `DELETE` and non-FK updates can be added later.

**Tags:** [audit, clarification, autonomous]

## Group description edit permission

**Design says:** The "Permissions" table marks "Edit description" as staff only. The "Group page" section says "Only a group's owners and staff can edit its description."

**What was done:** `PUT /groups/{id}` is staff only for every field, `description` included. Owners administer members (`/groups/{id}/members`) and nothing else. The first implementation let owners edit the description; it was reverted on the user's decision.

**Decided by:** HIL (user), 2026-11-03. The user said: "Only staff can edit group descriptions."

**Why:** The two statements conflict; the group page section is the more specific one, and letting owners edit a free-text description does not change access.

**Impact:** The design's permissions table is the rule; the group-page sentence saying owners edit the description should be corrected in the design doc.

**Tags:** [permissions, groups, design-issue, hil]

## Replace /groups/{id}/users routes with /members routes

**Design says:** Silent on API shape. Members "can include users and groups".

**What was done:** `GET /groups/{id}/members` (effective users with paths), `GET /groups/{id}/direct_members`, `POST /groups/{id}/members` (`user_id` or `group_id`), `DELETE /groups/{id}/members/users/{user_id}`, `DELETE /groups/{id}/members/groups/{group_id}`. The old `/groups/{id}/users` routes and `PATCH /users/{id}/groups/{group_id}` are removed.

**Decided by:** HIL (user), 2026-11-03. The user confirmed ("Okay").

**Why:** A member can now be a group, so a user-only route family does not fit.

**Impact:** The UI's group and user pages must move to the new routes in the UI round.

**Tags:** [api, groups, clarification, hil]

## Generated groups are labelled, not named

**Design says:** When staff create a group that needs delegation, `O` and `M` are created with it; a project gets a `pi_group`, a managers group and a `project_group`. Nothing is said about what they are called. A group has a `display_name` and a `unix_name`, and a null `unix_gid` means it is not a unix group.

**What was done:** A project's groups get the display names "<project name> PIs", "<project name> Managers" and "<project name> Members", with the project's name as stored. The administrator groups of a group `B` created with `administration` get "<B's display_name> Owners" and "<B's display_name> Managers". None of them gets a `unix_name` or a `unix_gid`. This holds everywhere the groups are made: the migration (`c5e1a7d39f20`), `membership.create_project_groups`, `membership.create_group` and the partial-groups branch of `POST /projects`. Display names need not be unique, so nothing is truncated or numbered. The slug and numbering helpers are gone: `slugify_group_name` and `unique_group_name`, and `_slugify` and `_unique_name` in the migration.

**Decided by:** HIL (user), 2026-12-03. Claude had first named them autonomously: `{slug}_pi`, `{slug}_managers` and `{slug}` for a project, `{B}_owners` and `{B}_managers` for a group, cut to 32 characters and numbered when taken. The user replaced that: "When we create the project groups do not create unix_name or unix_gid. Instead label it like <project_name> PI's/Member's/Manager's". Asked for the exact form, they chose "X PIs / X Members / X Managers". Asked whether a group's generated owners and managers groups get the same treatment, they answered "Yes, same treatment".

**Why:** The generated groups grant access; they are not unix groups. A slug was a unix name forced on them, and a readable label needs no truncation or numbering.

**Alternatives considered:** Keeping slug unix names next to the labels; the user ruled it out.

**Impact:** The migration creates three groups per existing project, labelled this way. To make a generated group a unix group, staff give it a `unix_name` and then allocate a `unix_gid`. Two groups can share a label (two groups called "Lab" each get a "Lab Owners"), so only the id tells them apart.

**Tags:** [groups, naming, addition, hil]

## Groups have a display_name and an optional unix_name

**Design says:** The Group properties are `display_name: string`, then `unix_name: unix name (format enforced by the application)`, then `unix_gid` ("null implies no unix group"). The design does not say whether either name is optional or unique. It says nothing about clients that read the old `name`.

**What was done:** `groups.name` is renamed `unix_name`. It stays `VARCHAR(32)`, unique, with the same format check (`[a-zA-Z0-9_-]`, at most 32 characters), and becomes nullable. The new `display_name` is `TEXT NOT NULL`. It is trimmed, a blank one is refused, and it is not unique. `GroupGet` and `user_groups_view` carry both names, plus a `name` that repeats `unix_name` (null when a group has none). Group paths are labelled with `display_name`: `path_names` in `group_members_view` and `user_groups_view`, and the "access comes through" text of the project removal 404. `GET /unix_groups` still answers `name`, now read from `unix_name`.

**Decided by:** HIL (user), 2026-12-03: "Lets move the current name field to `unix_name`, which is what it is. For backwards compatibility the API should return it as `name` as well. Then add a display_name which is just plain text. Lets use that to label the groups." Asked which name is required, they answered: "unix_name is no longer required. display_name is required now." Claude made three choices without asking the user: `TEXT` with no length limit (project names run to 255 characters and a label adds a word), no uniqueness on `display_name`, and trimming it.

**Why:** `name` always held the unix group name. Groups that are not unix groups had to invent one, and people saw that slug.

**Impact:** Clients that read `name` keep working. For a group without a `unix_name`, which includes every generated group, they get null. Clients that create groups must send `display_name`; a body with only `name` is a 422. The UI's changes wait for review.

**Tags:** [schema, api, groups, clarification, hil]

## Compatibility and constraints of the unix_name rename

**Design says:** Silent.

**What was done:**
- **Filters.** `/groups` accepts `name` as a filter or `order_by` key, meaning `unix_name`, both alone and inside `or=(...)`. `QueryParser` reads aliases from `Group.__table__.info['filter_aliases']`. Without the alias, the list helper would skip an unknown `name` filter and return every group. `user_groups_view` has a real `name` column, so `/users/{id}/groups` needs no alias.
- **Request bodies.** `POST /groups` and `PUT /groups/{id}` take `display_name` and `unix_name`, not `name`. `display_name` cannot be removed (400).
- **A `unix_gid` needs a `unix_name`.** The check `ck_groups_unix_gid_needs_unix_name` enforces it. `POST /groups` with a gid but no name is a 422. `PUT /groups/{id}` is a 400 when it would leave a gid without a name, whether by removing a unix group's `unix_name` or by giving a gid to a group that has none. `POST /groups/{id}/unix_gid` on such a group is a 409.
- **Migration.** Existing groups get `display_name = unix_name`, and `groups_name_key` becomes `groups_unix_name_key`.
- **Downgrade.** `name` is `NOT NULL` again. Groups without a `unix_name` get `group <id>`, whose space keeps it from colliding with any name the application accepts. `display_name` is dropped.
- **Audit details.** `group_created` records `display_name`, plus `unix_name` for a group made through `POST /groups`. `group_deleted` records both names. `metadata_changed` records a change to either.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Existing filter URLs keep working. A unix group needs a name on the system, and the `/unix_groups` export needs a name for every group it lists.

**Alternatives considered:** Accepting `name` in request bodies as an alias of `unix_name`. It was rejected because an old client would still fail on the missing `display_name`, and two spellings of one field invite conflicting values.

**Impact:** Staff should confirm the `group <id>` names the downgrade gives.

**Tags:** [schema, api, migration, groups, addition, autonomous]

## Automatic data migration

**Design says:** "A migration script moves data from the existing groups, user_groups, projects, and user_projects tables. Some records will be mapped by hand."

**What was done:** One alembic revision does the whole mapping: existing groups keep their rows (owner null); `user_groups` rows become direct user members; each project gets a pi group (members: `user_projects.role = 'PI'` rows plus `projects.pi` if it is a user id), a managers group (owner: pi group; member: pi group) and a project group (owner: managers group; members: pi group plus every `user_projects` row, `created_at` preserved; the group takes the rows' most common external manager as its `managed_by`); `is_primary` becomes `users.primary_project_id` (latest `updated_at` wins if a user has several). Effective membership is recomputed at the end. No records are mapped by hand.

**Decided by:** HIL (user), 2026-11-03. The user confirmed the automatic mapping ("Okay").

**Why:** The migration has to be runnable in CI against an empty database and in production without a manual step in the middle.

**Impact:** If some projects should reuse an existing group as their project group (for example a group that already has the project's unix_gid), staff do that after the migration by repointing `project_group_id` and deleting the generated group.

**Tags:** [migration, clarification, hil]

## Unix groups export endpoint

**Design says:** "A group with a non-null unix_gid maps to a Unix group. Every effective member of the group is a member of the Unix group." Effective membership is read by "Unix group generation, and downstream consumers".

**What was done:** `GET /unix_groups` (staff or API token) returns `[{id, name, unix_gid, members: [username, ...]}]` for every non-deleted group with a `unix_gid`, built from `group_effective_members` and `users.username`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The design names unix group generation as a consumer but gives it no interface.

**Impact:** Downstream tooling can switch from reading `user_groups` to this endpoint.

**Tags:** [api, unix-groups, addition, autonomous]

## Non-staff group listing

**Design says:** "Every group has a group page. Only its owners and staff can view it." Silent on listing.

**What was done:** `GET /groups` for a non-staff user returns only groups whose `owner_group_id` is a group the user is an effective member of. Staff see all; `include_deleted=true` (staff only) includes soft-deleted groups.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** A list that shows groups the user cannot open is not useful and leaks names.

**Impact:** None for staff.

**Tags:** [api, permissions, clarification, autonomous]

## Remove RoleEnum and add project PI routes

**Design says:** "role replaced by PI and member groups on project"; "pi_group has a null owner_group. Only staff change it."

**What was done:** `RoleEnum`, `user_projects.role`, `UserPostFull.primary_project_role` and `ManagedUserProjectPut.role` are removed. `GET /projects/{id}/pis`, `POST /projects/{id}/pis {user_id}` and `DELETE /projects/{id}/pis/{user_id}` (staff only) manage direct user members of `pi_group`. `joined_projects` and `GET /projects/{id}/users` expose `is_pi` (effective member of the pi group) and `is_primary` (`users.primary_project_id` matches) so existing consumers keep a flag.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The role is now derived from group membership; a PI route keeps the common case (add a PI to a project) a single call.

**Impact:** `isye-manifest-sync` and any other `/managed` caller that sends `role` must stop; unknown fields are rejected.

**Tags:** [api, projects, clarification, autonomous]

## Drop automatic unix_gid allocation

**Design says:** "unix_gid: unix group id, unique (null implies no unix group)".

**What was done:** The migration drops `trg_assign_lowest_unix_gid` (baseline `7ef6196182e3`) before it inserts any group, and downgrade recreates it. `trg_check_unix_gid_uid_unique` and the `chk_unix_gid_range` constraint stay. `POST /groups` without `unix_gid` creates a group with a null `unix_gid`. Staff allocate one on demand with `POST /groups/{id}/unix_gid` (`membership.allocate_unix_gid`): the lowest gid in 40000-60000 held by no group and no user's uid, taken under an advisory lock, audited as `metadata_changed` with `reason: allocated`; 409 if the group already has one or the range is full.

**Decided by:** HIL (user), 2026-11-03. Shown the dropped trigger, the user said: "Please make an endpoint that will allocate a unix_gid using the previous methodology."

**Why:** With the trigger in place every generated group (three per project in the migration, plus `_owners` and `_managers` groups on every `administration` create) would get a gid from the 40000-60000 range and appear in `/unix_groups` as a unix group. That uses up the range and exports groups nobody meant to be unix groups.

**Alternatives considered:** Keep the trigger and accept generated unix groups; keep it but skip it for generated groups through a session setting.

**Impact:** New groups are not unix groups until staff allocate or set a gid. The UI group page gets an "Allocate GID" action.

**Tags:** [schema, unix-groups, deviation, hil]

## Note trigger reads group membership

**Design says:** Silent. The baseline trigger `trg_check_user_in_project_for_note` rejects a `user_notes` row whose user has no `user_projects` row for the project.

**What was done:** The migration replaces `check_user_in_project_for_note()` so it checks that the user is an effective member of the project's `project_group_id` (`group_effective_members`). Downgrade restores the old function body.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Dropping `user_projects` would otherwise make every note tied to a user fail at runtime with "relation user_projects does not exist".

**Impact:** A note can be attached to a user who has access to the project through the pi group or any nested group, as well as a direct member. A project without a `project_group_id` accepts no user-tied notes.

**Tags:** [schema, migration, notes, addition, autonomous]

## Owner references cleared by deletion use owner_group_changed

**Design says:** Deletion "sets references to the group to null: `owner_group`, ..." and "writes audit log entries for all of the above". The contract says `metadata_changed` for each cleared reference.

**What was done:** For `groups.owner_group_id` the entry is `owner_group_changed` with `details {"old": <deleted id>, "new": null, "reason": "group_deleted"}`, `group_id` = the group that lost its owner, `member_group_id` = the deleted group, `caused_by` = the `group_deleted` entry. Data access, submit node, `pi_group_id` and `project_group_id` references use `metadata_changed` as the contract says, with `group_id` = the deleted group.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The design lists "`owner_group` changes" as their own logged change, and `owner_group_changed` is the action that answers "who used to own this group".

**Impact:** Anything reading the audit log for ownership history sees these under one action.

**Tags:** [audit, groups, clarification, autonomous]

## GET /groups keeps 403 for anonymous callers

**Design says:** Silent.

**What was done:** `GET /groups` raises 403 "User is not an admin" when there is neither a staff session, an API token nor a cookie user. A token without permission for the route also reaches this branch, which `test_token.py::test_use_token_on_unauthed_route` expects to be 403.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The router used to be admin-only and that test (not part of this change) pins the 403.

**Impact:** None for logged-in users.

**Tags:** [api, permissions, clarification, autonomous]

## joined_projects membership columns are nullable

**Design says:** Silent.

**What was done:** `joined_projects` LEFT JOINs the direct membership: `direct` says whether one exists, and `created_at` and `updated_at` are NULL for a user who reaches the project only through another group. `JoinedProjectView` (schema) makes those two fields optional. (`managed_by` was a column of this view while memberships carried it; it now lives on the group.)

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** There is no relationship row to take them from.

**Impact:** Consumers of `/projects/{id}/users` and `UserGetFull.projects` must handle nulls.

**Tags:** [schema, views, clarification, autonomous]

## create_project_groups sets the project columns

**Design says:** Silent.

**What was done:** `create_project_groups(session, actor_id, project)` returns the three groups and also sets `project.pi_group_id` and `project.project_group_id`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Every caller needs both steps; doing them in one place keeps them from drifting.

**Impact:** The project must already be flushed (its id is written into the audit `created_for`). Wave 2 callers need not set the columns again.

**Tags:** [projects, services, clarification, autonomous]

## Migration mapping details

**Design says:** The changelog: each project gets a pi group (PI role rows plus `projects.pi` if it is a user id) and a project group (pi group plus every `user_projects` row).

**What was done:** `projects.pi` is only added when a `users` row with that id exists (it was never a foreign key). Every `user_projects` row, PIs included, becomes a direct member of the project group with `created_at` and `updated_at` kept (the group's `managed_by` is the rows' most common external manager, else `APPLICATION`); PI rows are also direct members of the pi group with the same values. `users.primary_project_id` comes from `is_primary` ordered by `updated_at DESC, id DESC`. Existing `user_groups` rows copy over unchanged. Downgrade leaves generated groups in place, rebuilds `user_projects` from direct project-group and pi-group user members, sets `projects.pi` to the lowest direct pi member, and copies direct user members of every other group into `user_groups`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Keeping PIs as direct project-group members preserves their `created_at` and keeps the sync endpoints, which own a group's direct user members, working on the same rows as before.

**Impact:** A downgrade followed by another upgrade creates a second set of generated groups (`_2` names), because the first set is kept.

**Tags:** [migration, clarification, autonomous]

## Wave 2 behaviour pulled forward

**Design says:** Wave 2 reworks projects, users, forms and managed routes.

**What was done:** To keep the app importable and the wave 1 tests runnable: `POST /projects` creates the project groups; `POST /users` adds the user to `primary_project_id`'s project group and stores `primary_project_id`; `_patch_user_submit_nodes` uses `add_member`/`remove_member`; `POST` and `DELETE /projects/{id}/users` use the project group; both managed syncs use `add_member`/`remove_member` and set or clear `users.primary_project_id`; user form approval clears the user's direct memberships, adds the project group membership and sets the primary project. `PATCH /users/{id}/projects/{project_id}`, `PATCH /projects/{id}/users/{user_id}` and `PATCH /users/{id}/groups/{group_id}` are removed. `ManagedUserProjectPut` forbids extra fields (no `role`). `ProjectPost`, `ProjectPatch` and `ProjectTableSchema` gain `pi_group_id`, `project_group_id`, `expires_at` and lose `pi`. Five wave 2 test modules had their `RoleEnum` import removed so pytest can collect them; their role assertions fail until wave 2 rewrites them. Each stubbed spot has a `# TODO(wave 2)` comment.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The code could not import otherwise, and `user_factory` needs these paths.

**Impact:** Wave 2 agent P can keep or replace these; the audit of primary-project changes and the permission checks for project administrators are not done.

**Tags:** [api, scope, addition, autonomous]

## AuditLog has no Patch schema

**Design says:** The audit log is append-only.

**What was done:** `userapp/core/schemas/audit_log.py` has `AuditLogGet` and `AuditLogPost` only.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** A Patch schema for rows nothing may update would invite misuse.

**Impact:** None.

**Tags:** [audit, schema, omission, autonomous]

## member_of path orientation

**Design says:** "Every group this group is a member of, directly or through another group."

**What was done:** `GET /groups/{id}/member_of` returns `[{group, paths}]` where each path runs from the containing group down to `{id}` (for example `[C, B, A]`), shortest paths first, the same orientation as `group_effective_members.path`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** One orientation across every path the API returns.

**Impact:** The UI reads these paths the same way as the members table.

**Tags:** [api, groups, clarification, autonomous]

## Design inconsistency: unix_gid null vs automatic allocation

**Design says:** "unix_gid ... (null implies no unix group)" and "A group with a non-null unix_gid maps to a Unix group". The existing schema gives every inserted group a gid through `trg_assign_lowest_unix_gid`, and the old tests treat that as a feature.

**What was done:** See "Drop automatic unix_gid allocation".

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The two cannot both hold once groups are created as a by-product of other things.

**Impact:** Staff should confirm null-means-none is the intended rule.

**Tags:** [schema, design-issue, autonomous]

## Per-group and per-user log routes 404 on unknown ids

**Design says:** Silent. The contract only gives the filter conditions.

**What was done:** `GET /groups/{id}/audit_log` returns 404 when no group row exists (soft-deleted groups are found, so staff read their history). `GET /users/{id}/audit_log` returns 404 when no user row exists. A non-staff caller who is not allowed gets 403 first, as the dependencies run before the lookup.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** An empty list for a typo in an id looks like "nothing happened". A deleted user's entries have their ids set to null by the FK, so that route cannot show them anyway.

**Impact:** None for existing callers.

**Tags:** [api, audit, clarification, autonomous]

## AuditLogGet nests actor, member user and member group

**Design says:** The audit log lists ids only.

**What was done:** `AuditLog` has `actor`, `member_user` and `member_group` relationships (`lazy="selectin"`, `viewonly=True`). `AuditLogGet` returns them as `UserGet`/`GroupGet` next to the flat ids, on the list and the single-entry routes alike.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The pages that show the log need names, and the ids are kept so filters and `caused_by` chains still work. The `group_id` target is not nested; the group page already knows it, and the global list can look it up.

**Impact:** Each page of the log costs up to three extra `IN` queries (one per relationship). `group_id` has no nested group.

**Tags:** [audit, schema, addition, autonomous]

## Access summary shape

**Design says:** The group page shows "every access object the group is associated with, directly or through membership in another group". The contract gives `via` per object and `{project_id, name, display_name, as, via}` for projects.

**What was done:** Every row also has `group_id`, the group the object references, so a reader can tell which ancestor grants it. A project whose `pi_group_id` and `project_group_id` both fall in the group's reach gets one row per role (sorted by project id then role). Projects have no `group_id` on the contract list; it was added to them as the brief says. Deleted groups have no memberships, so nothing is reached through them. Asking about a deleted group returns 200 with whatever still references it (nothing, since deletion nulls the references).

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Without `group_id` a project reached through two ancestors cannot say which path belongs to which group, and one row per role matches the UI's "as" column.

**Impact:** The UI can group rows by `group_id`; a PI-group project can show twice.

**Tags:** [api, groups, clarification, autonomous]

## Unix group member rules

**Design says:** "Every effective member of the group is a member of the Unix group."

**What was done:** `/unix_groups` lists `users.username` only when it is not NULL, so a member without a username is skipped (they have no account to be a member of).

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** A NULL in a member list would break consumers.

**Impact:** A user whose username is later set appears on the next call.

**Tags:** [api, unix-groups, clarification, autonomous]

## Submit node audit

**Design says:** Audit log covers "access entry groups"; submit nodes are the login access entries (changelog).

**What was done:** Submit nodes are logged by the automatic tracking hook. `PUT /submit_nodes/{id}` writes one `metadata_changed` entry (`entity` `submit_nodes`, `group_id` = the group after the change) listing only the fields that changed, and nothing when nothing changed. Creation and deletion write `row_created` and `row_deleted` with the node's group in `group_id`, so all three show on that group's history. A group deletion that clears a node's group writes a `metadata_changed` for the node with `caused_by` pointing at the `group_deleted` entry. An unknown id is 404 as before.

**Decided by:** Autonomous (Claude). The user was not asked. Earlier only `PUT` was logged; create and delete came with the automatic tracking the user approved.

**Why:** Submit nodes are the login access entries, so a node gaining or losing its group is an access change and belongs on the group's history.

**Impact:** A group's history shows its nodes being created, renamed, moved and deleted.

**Tags:** [audit, submit-nodes, clarification, autonomous]

## Query parser timestamps and 400 on bad filters

**Design says:** Silent; this is the pre-existing filter syntax (README "Query Parser Docs").

**What was done:** `userapp/query_parser.py::cast_to_column_type` parses `datetime`/`date` columns with `fromisoformat`, so `?occurred_at=gt.2026-11-03T10:00:00` works on `/audit_log` and `?created_at=...` on any other list. `userapp/main.py` gains an exception handler that turns `ParserException` into a 400 `{"detail": "Invalid query parameters: ..."}`. Agent A's route-local `occurred_at` parsing in `audit_log.py` was removed in favour of this. Tests: `test_query_parser.py::test_gt_timestamp`, `test_invalid_timestamp`; `test_audit_log.py` covers the 400.

**Decided by:** Autonomous (Claude, reviewer). The user was not asked; found while reviewing agent A's workaround.

**Why:** `datetime(value)` is not a constructor, so every timestamp filter crashed, and an unhandled `ParserException` reached the generic 500 handler.

**Impact:** Any client that filtered on a timestamp column and got a 500 now gets results. Clients sending a bad filter now get a 400 with the parser's message instead of a 500.

**Tags:** [api, query-parser, error-handling, addition, autonomous]

## POST /projects with one group supplied

**Design says:** The contract: "if one is given, validate it exists and is not deleted and create only the missing one (record this as a delta)". The design's Project section describes the three-group structure only for the default case.

**What was done:** Both ids absent calls `create_project_groups`. With only `pi_group_id`: the managers group (owner = the given pi group, pi group a member) and the project group (owner = managers, pi group a member) are created and labelled as `create_project_groups` labels them. With only `project_group_id`: 400, "A project group needs a PI group: give both, a PI group alone, or neither", checked before anything is written (`create_project` in `userapp/api/routes/projects.py`; `test_project_group_without_a_pi_group_is_refused`). Both ids present: nothing is created. Created groups get `group_created` audit entries with `created_for` set to the project and the role.

**Decided by:** The PI-group-only case: Autonomous (Claude). The project-group-only case: HIL (user), 2026-12-14. It first created a lone PI group (no owner, not a member of anything); after Claude explained that this leaves PIs unable to manage members and possibly no managers group at all, and offered to wire the groups or refuse, the user chose: "refuse with a 400 and require either both groups or a PI group alone."

**Why:** A project group without a managers group would have no delegation tier, so a missing project group brings the managers group with it. A PI group can only be fitted to an existing project group by changing that group's owner and members, which is staff's call, so the API asks for both instead.

**Impact:** Deviates from the design's "create only the missing one" for the project-group-only case. The UI's create form helper text ("Leave blank to generate the PI, managers and project groups") should say a project group needs a PI group.

**Tags:** [projects, groups, deviation, hil]

## Project view rule

**Design says:** "Members of the pi_group edit the project's metadata." Silent on who may view a project.

**What was done:** `GET /projects/{id}`, `/projects/{id}/users` and `/projects/{id}/pis` allow staff, effective members of the pi group, and administrators of the project group (the managers). `GET /projects` and the notes routes stay staff only. The rule is `check_can_view_project` in `routes/projects.py`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The people who can edit the project or its members need to see it; security.py was not editable in this wave.

**Impact:** The dependency could move into security.py next to `check_can_edit_project`.

**Tags:** [permissions, projects, addition, autonomous]

## PI PUT field restriction

**Design says:** "Members of the pi_group edit the project's metadata"; "pi_group ... Only staff change it."

**What was done:** A non-staff PI whose body names any of `pi_group_id`, `project_group_id`, `accounting_group`, `staff1`, `staff2`, `ticket` gets 403, whether or not the value differs from the stored one. Staff changing `pi_group_id` or `project_group_id` must name a live group (404 otherwise); superseded 2026-12-10, nobody changes them ([details](#project-group-pointers-never-change)). The UI's project form disables the ticket field for non-staff and leaves it out of the body, as it already did for the other five.

**Decided by:** The field-set rule and the first five fields: Autonomous (Claude), the user was not asked. `ticket`: HIL (user), 2026-11-06: "PI's shouldn't be able to write the ticket field."

**Why:** Checking the field set rather than the diff keeps the rule independent of what the client last read. The ticket is staff's reference into their own system.

**Impact:** A UI form that always sends the whole project must omit those fields for PIs.

**Tags:** [permissions, projects, clarification, hil]

## Removal 404 names the access path

**Design says:** Silent. The contract asks the 404 to say when access comes only through another group.

**What was done:** `DELETE /projects/{id}/users/{uid}` and `DELETE /projects/{id}/pis/{uid}` look the user up in `group_members_view`. A non-direct member gets 404 "User is not a direct member of this project's group; access comes through A > B, C" (the display names of the groups below the project group on each path); no row gets 404 "User is not a member of this project's group". The pi route says "pi group". The removal itself goes through `remove_member`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The caller can only act on the groups below the one they edited.

**Impact:** The path text is meant for people; clients should not parse it.

**Tags:** [api, projects, clarification, autonomous]

## Primary project changes are audited

**Design says:** "Metadata changes ... project metadata" are logged; the primary project is silent.

**What was done:** `routes/_util.py::set_primary_project` sets `users.primary_project_id` for `PATCH /users/{id}`, form approval and the managed project sync, doing nothing when the value is unchanged. The automatic tracking hook logs the change as `metadata_changed` on `entity` `users` with `{"changes": {"primary_project_id": {"old", "new"}}}`, in one entry with any other field changed in the same write. `POST /users` with `primary_project_id` is logged as the user's `row_created`, whose `details.values` holds it. Earlier the helper wrote these entries by hand.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The primary project decides where usage is attributed, so changes to it need a trail; the contract asked for it on PATCH and wave 1 left TODOs for the rest.

**Impact:** Entries have no `group_id`; filter on `entity = 'users'`. They set `member_user_id`, so they appear on the user's own log.

**Tags:** [audit, users, addition, autonomous]

## PATCH users primary_project_id

**Design says:** Silent. The contract: "staff may set primary_project_id".

**What was done:** `UserPatch` gains `primary_project_id`. Staff sending it set it (null clears it, an unknown project is 404, membership is not required or created). A non-staff user editing themselves goes through `RestrictedUserPatch`, which ignores the field like every other staff-only field. `PATCH /users` now calls `session.expire_all()` before re-reading so the `projects` view rows show the new `is_primary`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The design says the primary project need not reference a membership.

**Impact:** None.

**Tags:** [api, users, clarification, autonomous]

## Managed sync with is primary false clears the primary

**Design says:** "A user keeps their primary project after removal from that project's group." Silent on a sync that lists a user without `is_primary`.

**What was done:** In `PUT /managed/{m}/projects/{id}/users`, a listed user with `is_primary: true` gets `primary_project_id` set to the project; a listed user with `is_primary: false` whose primary is this project has it cleared. Users the sync removes keep their primary project.

**Decided by:** HIL (user), 2026-11-03. The user confirmed this behaviour ("Okay").

**Why:** The old `is_primary` column was replaced on every sync, so a caller that stops saying "primary" expects it cleared. Removal is different and follows the design.

**Impact:** A sync that omits `is_primary` for a user whose primary is that project clears it.

**Tags:** [managed-sync, users, clarification, hil]

## Managed sync responses

**Design says:** Silent.

**What was done:** `PUT /managed/{m}/groups/{id}/users` returns the group's direct `GroupMembersView` rows (it returned `user_groups_view` rows before), and the project variant the project's direct `joined_projects` rows. A project sync on a project without a project group answers 404 (wave 1 answered 400). Syncs pass the cookie user as `actor_id`, None for an API token. The response query uses `populate_existing` so the `is_primary` it reports is the one just written.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Contract and identity-map correctness.

**Impact:** `isye-manifest-sync` readers of the group response now see `group_members_view` columns.

**Tags:** [managed-sync, api, clarification, autonomous]

## Membership PATCH tests removed

**Design says:** Silent.

**What was done:** `test_user_membership_patch.py` is deleted: it covered `PATCH /users/{id}/projects/{id}` and `PATCH /users/{id}/groups/{id}`, which wave 1 removed. The replacement route, `PATCH /groups/{id}/members/users/{user_id}`, went too when `managed_by` moved to the group; `test_groups.py::test_removed_routes` checks all three are gone.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Nothing the file tested survives.

**Impact:** None.

**Tags:** [tests, omission, autonomous]

## Test helpers and audit assertions

**Design says:** Silent.

**What was done:** `conftest.py` gains `db_rows` (read-only SQL), `audit_rows` (audit entries since the current test started, via an autouse fixture that remembers `MAX(audit_log.id)`), `plain_user_factory` (users without project or group, cleaned up) and `client_as`. `test_users.py` also stopped reusing the fixed username `unixuser100`.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The baseline seed resets id sequences each session, so user and project ids repeat across runs on the same database and old audit entries would match.

**Impact:** `test_membership.py` keeps its own copies of the same helpers.

**Tags:** [tests, addition, autonomous]

## canAdminister for non-staff

**Design says:** Owners and staff can edit membership; only they can view the pages.

**What was done:** `GroupMembersPanel` takes `canAdminister`; the group page passes `true` after the page fetch succeeded. Staff-only parts (user links) depend on `currentUser.is_admin`.

**Decided by:** Autonomous (Claude), per brief.

**Why:** `check_can_view_group` admits only staff and administrators.

**Impact:** If the API ever lets a non-owner view these pages, remove controls will show and the API will 403 them.

**Tags:** [ui, permissions, clarification, autonomous]

## User links in members table are staff only

**Design says:** The brief says the members table links to the user.

**What was done:** The link icon renders only for staff.

**Decided by:** Autonomous (Claude).

**Why:** `/users/edit` is a staff page; owners would land on an error.

**Impact:** Non-staff owners see names without links.

**Tags:** [ui, permissions, clarification, autonomous]

## Create and Show deleted controls live in the list view

**Design says:** Staff get "Create Group" and "Show deleted"; non-staff just see their list.

**What was done:** `src/app/groups/layout.tsx` (a server component with no auth) drops its "Add Group" button; the list view renders the buttons for staff. "Create Group" on `/groups/create` shows "Only staff can create groups." to non-staff.

**Decided by:** Autonomous (Claude).

**Why:** The layout cannot know who is viewing.

**Impact:** None for staff.

**Tags:** [ui, groups, clarification, autonomous]

## Group cells show ids, not names

**Design says:** Owner (link to the group).

**What was done:** The link text is "Group {id}". `/groups` rows have ids only.

**Decided by:** Autonomous (Claude).

**Why:** Resolving names needs an extra request per page and the list filters do not take `in.` lists as far as the contract says.

**Impact:** Names show on the target page. The API could nest `owner_group` to fix this.

**Tags:** [ui, lists, omission, autonomous]

## Audit log Group column shows ids

**Design says:** Group (link).

**What was done:** "Group {id}" link; Actor, Member user and Member group show names from the nested objects.

**Decided by:** Autonomous (Claude).

**Why:** `AuditLogGet` has no nested `group`.

**Impact:** API could add one.

**Tags:** [ui, audit, omission, autonomous]

## Audit filters apply on Search

**Design says:** Filters above the table.

**What was done:** Filter inputs apply on a Search button (and Enter); Clear resets. The group page history has no filters.

**Decided by:** Autonomous (Claude).

**Why:** Typing an id would otherwise fire a request per keystroke.

**Impact:** One extra click.

**Tags:** [ui, audit, addition, autonomous]

## Shared helpers and label prop

**Design says:** Silent.

**What was done:** `src/utils/fetchList.ts` adds `fetchJson`, `fetchList` (rows plus `X-Total-Count`), `ForbiddenError` and `submitJson`. `GroupAutocomplete` takes an optional `label`. `GroupMemberOfPanel` is exported from `GroupAccessPanel/`.

**Decided by:** Autonomous (Claude).

**Why:** Four pages needed the same 403 handling and totals.

**Impact:** `GroupAutocomplete` change is backwards compatible (agent P files untouched).

**Tags:** [ui, addition, autonomous]

## Deleted group page

**Design says:** "A deleted group shows an Alert and no edit controls."

**What was done:** Alert plus read-only form; the Members panel is hidden (deletion removes all memberships); Member of, Access and History remain.

**Decided by:** Autonomous (Claude).

**Why:** Nothing can be added to a deleted group (the API 404s).

**Impact:** None.

**Tags:** [ui, groups, clarification, autonomous]

## Alerts

**Design says:** Silent.

**What was done:** Group members use `ADD_MEMBER_SUCCESS(name)` / `REMOVE_MEMBER_SUCCESS(name)`; failures use `ACTION_ERROR`. Deleted-group and GID messages use the existing keys.

**Decided by:** Autonomous (Claude).

**Why:** No new keys needed.

**Impact:** None.

**Tags:** [ui, clarification, autonomous]

## Group pickers on ProjectForm

**Design says:** Staff-only PI group and Project group; blank on create generates the three groups.

**What was done:** Local GenericAutocomplete<Group> inputs labelled "PI Group" and "Project Group". On edit, a group id is sent only when set. Create has a "PIs" multi-select sending `pi_ids` when non-empty. The "generated group names as links in edit mode" requirement is met by the "PI group"/"Project group" chips on the project page (static labels; no group fetch, since a PI may not be allowed to read the groups).

**Decided by:** Autonomous (Claude).

**Why:** Avoids touching agent G's component; chips avoid a possible 403.

**Impact:** The chips show "PI group"/"Project group", not the generated names.

**Tags:** [ui, projects, permissions, clarification, autonomous]

## Members and PI tables

**Design says:** Members table below the metadata; PIs table; PI/primary flags.

**What was done:** ProjectMembersTable merges `GET /groups/{project_group_id}/members` with `GET /projects/{id}/users` (page_size=10000) by user id. Add/remove/primary use existing alert keys (ADD_MEMBER_SUCCESS, REMOVE_MEMBER_SUCCESS, UPDATE_PRIMARY_PROJECT_SUCCESS); failures go through ACTION_ERROR. MembershipPaths links groups only for staff. A project with no project group shows a short message. Remove renders only on direct rows (later superseded for both tables by the shared MembersTable, see "Member groups on every members table").

**Decided by:** Autonomous (Claude).

**Why:** Matches the ui-contract; the API enforces permissions.

**Impact:** None beyond the above.

**Tags:** [ui, projects, clarification, autonomous]

## Primary project on UserForm

**Design says:** Primary project replaces primary_project_role; only staff change it.

**What was done:** Role select removed. Primary project autocomplete shows for staff in create (optional, helper "Also adds the user to the project") and edit (null clears; sent only when changed). Non-staff do not see it.

**Decided by:** Autonomous (Claude).

**Why:** The API ignores the field for non-staff.

**Impact:** The create form no longer requires a project.

**Tags:** [ui, users, clarification, autonomous]

## User tables

**Design says:** Silent on the user page tables beyond the primary project rule.

**What was done:** UserProjectTable: PI check, Primary star (PATCH /users/{id} {primary_project_id}), Remove only for a direct row (`direct`), otherwise "via group". UserGroupTable uses UserGroupsView with MembershipPaths (linkGroups follows adminView) and Remove for direct rows; the Point Of Contact column is dropped (field removed). Email page sends `is_pi=eq.true`.

**Decided by:** Autonomous (Claude).

**Why:** Follows the contract.

**Impact:** The non-staff view of these tables shows no controls, as before.

**Tags:** [ui, users, clarification, autonomous]

## Member groups on every members table

**Design says:** Section "Access management UI": "The members view is a table of every user with access through the group. One column shows how each user has access", and "All access management pages include membership management for their group." The project section says PIs and managers manage project membership; it does not say whether the page offers groups as members.

**What was done:** One shared `MembersTable` component (`src/components/MembersTable/MembersTable.tsx`) renders the member groups (a "Direct" chip, removable) above every user with access and their paths, with an "Add user" and an "Add group" picker side by side. `GroupMembersPanel` (group page, data access page), `ProjectMembersTable` and `ProjectPiTable` all render it with their own routes. For the project pages the API gained `GET/POST /projects/{id}/groups`, `DELETE /projects/{id}/groups/{gid}` (project group; staff, PIs and managers, as `/users`) and `GET/POST /projects/{id}/pi_groups`, `DELETE /projects/{id}/pi_groups/{gid}` (pi group; staff only, as `/pis`), returning `group_members` rows (`GroupMemberGet`). The GET routes use the project view rule, so a non-staff PI, who cannot read the pi group through `/groups/{id}/direct_members` because that group has no owner, still sees its member groups.

**Decided by:** HIL (user). The user asked "Why can I only add users to the project group, make it so I can add groups as well. Also I want to see the groups in the project members membership, not just the users," then "the same goes for all places where I can add members to groups I want to see all the members and be able to add members of both types."

**Why:** The group page already listed and added member groups; the project pages went through `/projects/{id}/users` and `/pis`, which only take a user id. Project-level routes keep the project page on the project's permission rule rather than the groups' owner rule.

**Impact:** Additive API surface: six routes, tested in `test_projects.py` (`TestProjectGroupMembers`, `TestProjectGroupMemberPermissions`). Adding the pi group to the project group at creation now shows as a member group row on the project members page, which is the design's wiring made visible. The user pages (a user's own groups and projects) are unchanged: they add a user to groups, not members to a group.

**Tags:** [api, ui, projects, membership, addition, hil]

## Expiry and data access are left out of this update

**Design says:** The "Project" section gives projects `expires_at`, groups have `expires_at` in the groups schema, and the "Data access" section describes `backing_stores` and `data_access` as access metadata on groups, with list/edit pages in the UI.

**What was done:** Removed from the migration, models, schemas, routes, tests and UI: `groups.expires_at`, `projects.expires_at` (with `GET /projects?include_expired` and the "Expire project" control), the `backing_stores` and `data_access` tables, `/backing_stores` and `/data_access`, the `data_access` part of `GET /groups/{id}/access`, the Data Access nav and pages, the project Data Access tab and the group page's data access table. `DELETE /projects/{id}` deletes the row again (as before this work, plus the project's notes); the project's groups stay, `users.primary_project_id` is cleared by the database, and the UI has a staff-only "Delete project" button in its place.

**Decided by:** HIL (user), 2026-11-05: "I would like to keep this update a bit more simple and stick to just migrating to the new groups based user management. Can you please clear out any code that related to the `expires` additions and data access tables." Returning project deletion to a hard delete and leaving the project's groups in place was Claude's reading of that (the soft delete existed only because of `expires_at`); the user was informed in chat.

**Why:** Scope: this update is the group-based membership migration only.

**Impact:** Supersedes the earlier entries on expiry, soft project deletion, backing stores and data access, which are removed from this log. Deleting a project leaves its `_pi`, `_managers` and project groups behind as ordinary groups; staff delete them separately if they are not wanted. The design's data access section is unimplemented and can be a later round.

**Tags:** [schema, api, ui, data-access, projects, omission, hil]

## managed_by moves from memberships to groups

**Design says:** Silent on `managed_by`; the previous schema tagged each `user_projects` / `user_groups` row with the system that owned it, and this log's earlier entry kept that per membership row.

**What was done:** `groups.managed_by entity_manager_enum NOT NULL DEFAULT 'APPLICATION'`; `group_members` has no `managed_by`. Staff set it on `POST /groups` and `PUT /groups/{id}` (audited as `metadata_changed`); `GroupMemberPost`, `UserProjectPost` and the member views no longer carry it, and `PATCH /groups/{id}/members/users/{uid}` is gone. A managed sync (`PUT /managed/{m}/groups/{id}/users`, `/projects/{id}/users`) claims the group: an `APPLICATION` group becomes `{m}`-managed (audited, reason `managed_sync`), a group another system manages is refused with 409, and then every direct *user* member not in the list is removed and every listed user added; member *groups* (for a project group, its pi group) are left alone. The migration gives a group the manager found on its old membership rows (the most common non-`APPLICATION` one if several), else `APPLICATION`, and maps it back per row on downgrade. The UI shows a "Managed by X" chip on the group page, a "Managed by" select on the group form (staff only), and a warning above the members table of a managed group (also on the project members page) that the next sync replaces hand-made changes.

**Decided by:** HIL (user), 2026-11-05: "I want to move the `managed_by` field to the group. A group can be managed but not individual memberships to a group." The sync rules (claim on first sync, 409 for a foreign manager, full replacement of user members, groups untouched), the migration's most-common-manager rule and the UI warning are Claude's; the user was informed in chat.

**Why:** A membership is either synced from a system or made by hand; mixing both in one group made the old per-row ownership rules (skip rows owned by someone else) hard to reason about.

**Impact:** Behaviour change for the external syncs: a hand-added user in a Manifest-managed project used to survive syncs and is now removed by the next one. Before migrating, projects or groups whose rows mix managers should be checked: `SELECT project_id, array_agg(DISTINCT managed_by) FROM user_projects GROUP BY project_id HAVING count(DISTINCT managed_by) > 1` (and the same on `user_groups`). Supersedes the entries on per-membership `managed_by`, which are removed from this log; `joined_projects` carries `direct` instead of `managed_by`.

**Tags:** [schema, api, managed-sync, migration, ui, deviation, hil]

## Review fixes after the managed_by move

**Design says:** Silent on all four points. The "Audit log" section asks for membership and access-entry changes to be logged; the "Access management UI" section says the project pages are for PIs and managers.

**What was done:** (1) `POST /submit_nodes` and `PUT /submit_nodes/{id}` check the group with `get_live_group`: an unknown or deleted group is a 404 (an unknown one used to be a 400 from the foreign key). (2) The `metadata_changed` entries for `users.primary_project_id` (`set_primary_project`, and the one written by `POST /users`) carry `member_user_id`, so `GET /users/{id}/audit_log`, which selects on member or actor, shows them. (3) `PUT /groups/{id}` with `managed_by: null` is a 400 instead of a NOT NULL violation. (4) `POST /users` with `submit_nodes: null` is treated as an empty list instead of a 500. (5) UI: `ProjectPiTable` reads the pi group's member groups through `GET /projects/{id}/pi_groups` again; reading `/groups/{pi_group_id}/direct_members` returned 403 for every non-staff PI, because the generated pi group has no owner, and the whole table was replaced by the access error. (6) UI: the primary-project star on a user's projects table and on the project members table also revalidates the cached user record, so the user form cannot write the old primary project back. Edge-case tests were added for these and for: the data migration itself (`test_migration_data.py` builds a scratch database at `b2f6d8e4a9c1`, seeds `user_projects`/`user_groups`/`projects.pi` rows, upgrades and checks names, memberships, `managed_by`, primary projects, views and audit rows, then downgrades and checks the rows that come back), duplicate names and uid collisions on `PUT /groups/{id}`, a deleted group as an owner on `POST /groups`, two projects whose names slug the same, a managed sync dropping a user who keeps access through a member group, a sync reclaiming a group staff handed back, and a refused sync writing no audit row.

**Decided by:** Autonomous (Claude), from the review the user asked for on 2026-11-05; the user was informed in chat.

**Why:** Each is a case where the implementation contradicted its own rules (the audit route's selection, the PI table's permission, the enum column's NOT NULL) rather than a new design choice.

**Impact:** `POST /submit_nodes` with an unknown group changes from 400 to 404. The migration test needs CREATEDB on the test role (CI's postgres superuser has it) and skips otherwise; it runs in about four seconds.

**Tags:** [api, ui, audit, submit-nodes, addition, autonomous]

## Staff can view the site as another user

**Design says:** Silent. The "Access management UI" section describes what group owners and PIs see, which staff could not check without logging in as them.

**What was done:** `POST /impersonate/{user_id}` (staff only) reissues the `login_token` cookie for the target user: the token carries the target's id and the target's own `is_admin`, plus `impersonator_id` (the staff member) and the same `session_id`, so the CSRF cookie keeps working; it expires after an hour or when the original login would have, whichever is sooner. Every permission check and audit actor already comes from that token, so from then on the API answers, permits and records every request, reads and writes, exactly as it would for that user. `POST /impersonate/stop` reissues a cookie for the staff member with the `is_admin` they have in the database now and the original login's expiry (viewing and coming back never stretches a login past what OIDC granted); a staff member deleted meanwhile is logged out. Whether the caller is staff is decided by the database, not the cookie's flag, so a demotion takes effect at once, and API tokens or `ALLOW_ADMIN_ACCESS` do not grant it. Calling the first route while already viewing as someone restarts from the staff member (no chaining); staff may view as other staff. Both routes are 404, and an impersonated cookie stops being a login, unless the API has `ALLOW_IMPERSONATE=true`. `GET /me` returns `impersonator` (the staff user, or null) and `can_impersonate` (staff, flag on, not already viewing as someone). UI: a small person button fixed in the bottom right (`ImpersonationFab`), shown only when the UI was built with `NEXT_PUBLIC_ALLOW_IMPERSONATE=true` and `can_impersonate` is set, or a session is running (`impersonator` set, so the way back is never hidden), opens a popover with a user picker, or, while viewing as someone, with who that is and a button to go back; the page reloads on either change so nothing cached for the other user remains. Tests in `test_impersonation.py` cover the flag (off unless exactly `true`, running sessions end when it is switched off), permissions as the target, writes under the user's CSRF session, audit actor, no chaining, stop after demotion and after deletion.

**Decided by:** HIL (user), 2026-11-06: asked how hard "seeing the UI as another user" would be, approved Claude's cookie-reissue proposal with "Make these changes. You should allow writes well impersonating though", then "You can remove the audit capability, I don't plan to use this in prod. Can you only enable this if I have a ALLOW_IMPERSONATE set to true in a env variable?" and asked for the floating person button with a picker or a logout button. Claude's own choices, the user informed in chat: one-hour expiry capped at the login's own, 404 (not 403) while the flag is off, invalidating running impersonated cookies when the flag goes off, no chaining, allowing staff targets, the database deciding who is staff. The last two lifetime rules came out of the security review the user asked for afterwards.

**Why:** The identity is only ever the login cookie, so reissuing it gives an exact view with no UI-side pretending and no changes to any permission check. The audit log names the viewed user as actor (an `impersonator_id` column was built and then removed at the user's request). Since 2026-12-02 the staff member is recorded again, in `details.impersonator_id`, and the session's start and stop are logged; see [Every write is audited automatically](#every-write-is-audited-automatically).

**Impact:** Nothing changes with the flag unset. With it set, audit rows written during a "view as" session name the viewed user as actor and the staff member in `details.impersonator_id`. The feature is still meant for development and support environments only. `ALLOW_IMPERSONATE` is read per request by the API; `NEXT_PUBLIC_ALLOW_IMPERSONATE` is baked into the UI at build time (2026-11-06, user: "Make sure the UI also needs to have the ALLOW_IMPERSONATE env variable set"). Neither is documented anywhere else yet.

**Tags:** [auth, api, ui, addition, hil]

## PIs and group owners can look up every user and group

**Design says:** The "Access management UI" section has PIs and managers adding members to their groups; the "Permissions" section gives non-staff access only to the groups they administer and says nothing about listing users. The earlier entry on group permissions made `GET /users` staff-only and `GET /groups` return only the groups a non-staff user administers, which left their "Add user" picker empty and their "Add group" picker limited to their own groups.

**What was done:** A caller is a *group administrator* when staff or an effective member of some live group's owner group (`membership.administers_any_group`; PIs qualify because the pi group owns the managers group). `GET /users`: staff get the full record as before; a group administrator gets every user but only `id`, `name`, `netid`, `email1` (`UserLookupGet`) and may filter only on those columns (anything else, including inside `or=(...)`, is a 400, so hidden fields cannot be probed through filters); everyone else is still 403. The same four fields are all a non-staff caller sees of another user anywhere: `GET /groups/{id}/members` and `GET /projects/{id}/pis` (`GroupMembersLookupView`) and `GET /projects/{id}/users` (`JoinedProjectLookupView`, project fields unchanged) return them to non-staff, who may filter only on the columns they see (`routes._util.check_filter_columns`); staff get the full rows. The nested users in group member rows, audit log entries and a project's `staff1`/`staff2` are `UserLookupGet` for every caller, staff included. `GET /groups`: a group administrator gets every live group, or only the groups they administer with `administered=true`; a user who administers nothing still gets an empty list; `include_deleted` stays staff-only. UI: the pickers are unchanged (they already read `/users` and `/groups`); the Groups page for a non-staff user now shows the groups they are in (`UserGroupTable` on `/users/{me}/groups`) with a link into the ones they administer, read from `/groups?administered=true`. Tests in `test_membership.py` (`TestOwnersAdministerGroups`) and `test_projects.py` (`TestProjectPermissions`).

**Decided by:** HIL (user), 2026-11-06: "update the api to allow PIs to see all users and groups? For the Group table for PI's we should just show the groups they are in but when they go to add users and groups to groups they manage they should see them all as options." Claude's own choices, the user informed in chat: "PI" read as "administers at least one group" (covers group owners too, which the same pickers serve), the cut-down user record and the filter whitelist, `administered=true` as the switch for the table's links. Then HIL (user), 2026-12-03, after review found a PI or manager could add any user and read their phone numbers from the member list: "non-admins should only be able to see name, netid, and email1". Claude's own choices, the user informed in chat: keeping `id` (routes and links address users by it), and narrowing the nested records for staff too rather than branching by role.

**Why:** The pickers need the whole directory, and nothing in the current data model gives a PI a narrower sensible set. Returning the full user record to every group owner would hand out phone numbers and unix ids to anyone who owns a group, so the lookup is limited to what a picker shows.

**Impact:** Behaviour change for non-staff callers of `GET /groups`: the plain list is now every live group, not the administered ones. Any user who owns a group can enumerate all users' names, netids and emails, and nothing more about them. Not changed: a user's own records (`/me`, `/users/{me}`), which still include notes about the user and the note's other users in full; that predates this work.

**Tags:** [api, ui, groups, users, security, deviation, hil]

## No Details tab for non-staff group administrators

**Design says:** "Only staff edit group metadata" (Permissions); the "Access management UI" section describes the group page's members management for owners and says nothing about them seeing the metadata.

**What was done:** `GroupShell` leaves the Details page out of a group's tabs unless the viewer is staff, and `/groups/details/?id=N`, which every link into a group points at, redirects a non-staff viewer to `/groups/members/?id=N`. The API is unchanged: `GET /groups/{id}` still answers for the group's administrators, the UI just does not present a page for it.

**Decided by:** HIL (user), 2026-11-06: "Lets drop group details for non admins as well. We don't need to hide the info but we don't need to show it."

**Why:** The details form is read-only for non-staff and showed nothing they act on; Members is the page they come for.

**Impact:** Supersedes the Details-page part of the "canAdminister for non-staff" entry's UI description. The Access and History tabs stay for non-staff administrators.

**Tags:** [ui, groups, permissions, clarification, hil]

## Link icons lead the name and follow the view rule

**Design says:** Silent on table layout. The "Permissions" section lets a project be viewed by staff, its PIs and its managers, which is the API's project view rule.

**What was done:** `makeLinkedTextCell` (`src/components/TableCells/TableCells.tsx`) renders the link icon in a fixed-width span before the text, so the icons line up in one column whatever the name's length, and takes an optional `canOpen(row)`; a row that may not be opened keeps the space and shows no icon. A user's projects table (`UserProjectTable`, on `/users/me` and the staff user page) links a project only when the viewer is staff or the row has `is_pi`; the groups table (`UserGroupTable`, on `/users/me`, the staff user page and a non-staff user's Groups page) links a group when the viewer is staff or the row has `is_owner`. For that, `user_groups_view` gained `is_owner` (the user is an effective member of the group's owner group), which the table shows as a sortable "Owner" check column, like the projects table's PI column, and sorts on first by default (owned groups first, then by name). A group the user owns but is not in does not appear, as the table lists the groups they are in.

**Decided by:** HIL (user), 2026-11-06: "On the users /me page if they are not the PI of a project remove the link. On all table please put the link before the name string but in the same cell. That way it is in the same column for every name length." and "In the /me how hard would it be to make it so I can have a similar link to all the groups I am a owner of? ... I would also like to see those groups first or have a column that indicates Owner with a check mark like the PI check that I can sort on." Putting the flag in the view (sortable server-side) instead of a second request was Claude's.

**Why:** A link into a page the reader cannot open only produced the access error; the icon column keeps the names aligned.

**Impact:** Managers (members of the managers group) can open a project page by the API's rule but get no link from their own projects table, since that view does not say who is a manager; they reach it from the Groups page.

**Tags:** [ui, schema, users, projects, clarification, hil]

## Generated project groups get a description naming the project

**Design says:** The "Project" section has the migration create a pi, managers and project group per project; it says nothing about their descriptions.

**What was done:** The migration (`c5e1a7d39f20`) sets `groups.description` on the three groups it creates for each project: "PIs of project <name>", "Managers of project <name>" and "Members of project <name>", using the project's name as stored.

**Decided by:** HIL (user), 2026-11-06: "can you update the migration to comment for each group that is a proejct group you create: \"Members of project <x>\", and for the pi group: \"PIs of project <x>\", and finally \"Managers of project <x>\". Just to add a clear link for people first coming in."

**Why:** People who first come to a group see which project it belongs to. The display names carry the project name as well (see [Generated groups are labelled, not named](#generated-groups-are-labelled-not-named)); the description says it in a sentence.

**Impact:** Migration only. Project groups created later through the API get no description unless the caller passes one.

**Tags:** [migration, groups, projects, clarification, hil]

## Every write is audited automatically

**Design says:** "Audit log": "Every change writes an append-only audit log entry in the same transaction as the change." The "Logged changes" list names membership, owner group, group creation and deletion, and metadata of groups, quotas, access entry groups and projects. Logins and impersonation are not mentioned.

**What was done:** `services/audit.py` registers an `after_flush` hook on `AuditedSession`, the session class `db.get_async_session` builds. Every row the ORM flushes is logged in the same transaction: inserts as `row_created` (`details.values`), updates as `metadata_changed` (`details.changes`, only columns whose value changed, nothing if none did) and deletes as `row_deleted` (`details.values`, the row's last loaded values), each with `entity` and `entity_id`. The group tables (`groups`, `group_members`, `group_effective_members`) and `audit_log` itself are left to the membership service, whose hand-written entries are unchanged, because one action there spans several rows and links them with `caused_by`.

The actor comes from a request-scoped `AuditContext`: the cookie dependency sets `actor_id` (the user the session runs as) and `impersonator_id`, the API token dependency sets `token_id`, and `session_generator` hands it to the session. Every entry, hand-written or automatic, gets `details.impersonator_id` and `details.token_id` when they are set. New actions `login` (OIDC callback), `logout` (when the cookie is valid), `impersonation_started` and `impersonation_stopped` (actor = the staff member, `member_user_id` = the viewed user) are written by the security routes. `GET /audit_log` and the per-user and per-group routes return `entity` and `entity_id`.

Hand-written entries removed because the hook covers them: user creation and primary project changes, project updates, submit node updates and the reference clearing done by group deletion. `services/access.py::apply_and_audit` is gone.

**Decided by:** HIL (user), 2026-12-02. The user asked "Can the audit log track changes beyond group updates? Can you add the ability to track all actions easily?"; Claude proposed the flush hook, entity columns, request context and the login/logout/impersonation events, keeping the hand-written group entries, and the user replied "Yes I prefer that idea."

**Why:** Hand-written calls covered only the routes someone remembered; new tables and routes are now covered with no extra code. The impersonator has to be recorded because a "view as" write is otherwise indistinguishable from the viewed user's own.

**Alternatives considered:** Postgres triggers, rejected because the database does not know the request's actor or impersonator; explicit `audit.log` calls in every route, rejected as the thing that kept being forgotten.

**Impact:** The log grows by one entry per row written, including form submissions and token permissions. A write made through Core (`session.execute(insert(...))`) or raw SQL is not seen by the hook; only bulk ORM `UPDATE`/`DELETE` is refused (see [Bulk writes are refused so nothing skips the log](#bulk-writes-are-refused-so-nothing-skips-the-log)). The UI's audit table needs the new actions and the entity columns.

**Tags:** [audit, schema, auth, addition, hil]

## What automatic audit entries record

**Design says:** Silent beyond "details: jsonb (old and new values for metadata changes)".

**What was done:** In `services/audit.py::_entry`:

- `created_at` and `updated_at` are never recorded.
- `tokens.token` (the bcrypt hash) is recorded as `"<redacted>"`; the entry still says it was set or changed.
- An entry about a `users` row sets `member_user_id` to that user, so changes to a person's record show on `GET /users/{id}/audit_log`. A deleted user's `row_deleted` leaves it null (the foreign key would point at nothing), and a user deleting themselves is logged with a null actor for the same reason.
- An entry about a `submit_nodes` row sets `group_id` to the node's group.
- Group deletion clears submit node and project references inside `audit.cause(session, caused_by=<group_deleted id>, reason="group_deleted")`, so those entries carry `caused_by` and `details.reason`. `GET /groups/{id}/audit_log` also returns entries whose `caused_by` is one of that group's `group_deleted` entries.
- Creating a project logs its `row_created` and then a `metadata_changed` setting `pi_group_id` and `project_group_id`, because the groups are created after the project row.

**Decided by:** Autonomous (Claude). The user was not asked. Claude's proposal said the per-user and per-group views would not be widened; putting user-row entries on the user's own log and deletion consequences on the group's history widens both.

**Why:** A person asking "what changed on my account" expects their own record's changes on their own log; the token hash is not secret on its own but has no use in a log; the deleted group's history otherwise lost what the deletion did to things outside it.

**Impact:** A user's own log now includes edits staff made to their record (name, email, phones, `is_admin`, ...), which they can already see on their profile. Staff should confirm they want that visible.

**Tags:** [audit, users, groups, clarification, autonomous]

## Bulk writes are refused so nothing skips the log

**Design says:** Silent.

**What was done:** A `do_orm_execute` listener on `AuditedSession` raises `RuntimeError` for a bulk ORM `UPDATE` or `DELETE` on any table outside the group tables, since such statements never reach the flush hook. The routes that used them now load the rows and change them through the session: deleting a token permission, replacing a project note's user links, deleting a note, and deleting a project's notes with the project. `PUT /submit_nodes/{id}` and `PATCH /users/{id}` use `update_one_endpoint` instead of their hand-rolled compare-and-log code.

Deleting a project used to query its notes after the delete, when the `user_notes` cascade had already emptied the link table, so its notes were never deleted. It now loads them first.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** Without the guard a later bulk statement would change rows silently, and the gap would not show until someone needed the log.

**Impact:** Code that needs a bulk write on a tracked table has to load the rows or write its own `audit.log` entry. The note fix means deleting a project now deletes its notes.

**Tags:** [audit, api, projects, addition, autonomous]

## Database cascades are not logged

**Design says:** "Every change writes an append-only audit log entry."

**What was done:** Nothing. Changes the database makes through `ON DELETE` rules are not logged: `user_notes` rows of a deleted user or project, a user's `primary_project_id` set to null when their primary project is deleted, and other rows removed by a user's deletion.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The flush hook only sees rows the ORM writes. The parent deletion is logged with the row's last values, which is enough to tell what went with it.

**Alternatives considered:** Loading every dependent row before each delete, rejected as costly and easy to get out of step with the schema.

**Impact:** "Why did my primary project become empty" is answered by the project's `row_deleted`, not by an entry on the user.

**Tags:** [audit, schema, omission, autonomous]


## Owners manage users, staff manage member groups

**Design says:** Permissions: "Add or remove members" is allowed to staff and owners, members being users and groups alike.

**What was done:** `POST /groups/{id}/members` with a `group_id` is 403 for non-staff; `DELETE /groups/{id}/members/groups/{gid}`, `POST /projects/{id}/groups` and `DELETE /projects/{id}/groups/{gid}` are staff-only. Owners still add and remove users. `GET /groups` gives non-staff only the live groups they administer (`administered=true` is accepted and changes nothing). The UI shows a members page's Groups table, with its picker, to staff only (`MembersTable` `showGroups`). Tests: `test_membership.py` (`test_owner_cannot_add_or_remove_a_group_member`, `test_group_listing_for_an_owner`), `test_projects.py` (`test_pi_and_manager_read_member_groups_but_only_staff_change_them`).

**Decided by:** HIL (user), 2026-12-07: "Update management so that group owners can mutate user membership, and admins can mutate user and group membership. This means we no longer need to reveal group membership to everyone." Claude read the second sentence as dropping the every-group listing for non-staff, since its only use was the add-group picker.

**Why:** Nesting groups changes who can reach what across the system, which is a staff decision.

**Impact:** Supersedes the group half of [PIs and group owners can look up every user and group](#pis-and-group-owners-can-look-up-every-user-and-group) (the user lookup is unchanged) and, for non-staff, the add-group part of [Member groups on every members table](#member-groups-on-every-members-table). Owners keep reading `GET /groups/{id}/direct_members` and `/projects/{id}/groups`; the UI no longer asks for them for non-staff.

**Tags:** [api, ui, groups, membership, permissions, deviation, hil]

## Project sub-groups, collaborations and access groups

**Design says:** Project: a pi group, a managers group that owns the project group, and the project group. Nothing about other groups around a project.

**What was done:** No schema change: the managers group (the project group's owner) links them. In `services/access.py`:

- `project_sub_groups`: every live group that is a member of the project group at any depth, with every path from the project group down (`membership.member_group_paths`). Route `GET /projects/{id}/sub_groups`, project view rule.
- `project_collaborations`: every live group whose `owner_group_id` is the managers group, except the project group. Sub-groups the managers own were listed too until 2026-12-10; now they are left out, matching the user's definition ([details](#create-sub-groups-and-collaborations-under-a-project)). Route `GET /projects/{id}/collaborations`, project view rule.
- `project_access_groups`: live groups with a `unix_gid` that contain the project group, a sub-group or a collaboration, directly or not, with the paths down to them. Route `GET /projects/{id}/access_groups`, staff only.

The paths responses are `GroupPathsGet` (`group`, `paths`, `path_names`). The project's Access page (`src/app/projects/access/view.tsx`) shows them as "Project Sub-Groups", "Project Collaborations" and, for staff, "Project Access" (`src/components/ProjectGroupsPanel`). A row links to the group's page for staff, and for others when the group is owned by the managers group, whose effective members (managers and PIs) own it. Only staff create these groups, as every group. Tests: `test_projects.py` `TestProjectGroupClasses`.

**Decided by:** HIL (user), 2026-12-07: a Sub-Group "is a member of the project group and owned by the projects manager group", a Collaboration Group "is not a member of the project group and is owned by the projects manager group", an Access Group "wraps one of the other three groups and has a unix group/gid"; "PIs/managers don't see the Access Groups category, just admins". Answering Claude: "Only staff create groups. List subgroups but I consider the projects members group the project group which is already the main group that shows up for that project so we need not list it twice", and the access table lists "Only ones with a GID".

**Why:** Reading the classes from ownership and membership keeps the data model as it is; a group changes class when staff change its owner or memberships.

**Impact:** Sub-groups are "members at any level", so a staff-owned group nested in a sub-group is listed even though the managers do not own it (its row has no link for them). Three new read routes; `GET /projects/{id}/groups` (direct member groups) stays.

**Tags:** [api, ui, projects, groups, addition, hil]

## What the three project tables leave out

**Design says:** Silent.

**What was done:** Sub-groups leave out the project's pi group, which the design makes a member of the project group, and any group reached only through it. Access groups leave out the project group, its sub-groups and its collaborations themselves, even when one has a GID.

**Decided by:** Autonomous (Claude). The user was not asked.

**Why:** The pi group has its own PIs page, the same reason the user gave for not listing the project group twice. A group already in one of the project's tables would otherwise appear again as wrapping another.

**Impact:** A project group or sub-group that has a unix GID itself is not in the Access table; staff see its GID in the Sub-Groups table's GID column.

**Tags:** [api, projects, groups, clarification, autonomous]

## Groups list names owners and drops the GID

**Design says:** Silent on the list's columns.

**What was done:** `Group.owner_group_name` is a `column_property` (a correlated subquery on the owner's `display_name`), so every `GroupGet` carries it with no extra request. The groups list's Owner cell shows it cut to 10 characters with "…", the full name in a tooltip, linked to the owner. The GID column is gone. Test: `test_groups_name_their_owner`.

**Decided by:** HIL (user), 2026-12-07: "In the Group Table the Owner should have the Group name, elipse after 10 chars." and "Remove Unix GID from Groups table". The column property is Claude's choice.

**Why:** The earlier entry [Group cells show ids, not names](#group-cells-show-ids-not-names) left this open because the rows carried ids only.

**Impact:** Supersedes that entry for the groups list (the audit log still shows ids). `owner_group_name` is read only and cannot be filtered or sorted on.

**Tags:** [api, ui, groups, lists, addition, hil]

## Read-only Details pages and Metadata pages

**Design says:** "The project page keeps its current layout: the standard metadata fields at the top and the members table below."

**What was done:** Projects, groups and users each have a Details page (`ProjectOverview`, `GroupOverview`, `UserOverview`) that every link to them lands on. It shows everything about the record read only, in sections. The edit form that was the Details page is now the Metadata page (`ProjectMetadata`, `GroupMetadata`, `UserMetadata`). Each section heading (`DetailSection`) links to the page that edits that part: Metadata, Members, PIs, Access, Notes, Projects, Groups, Submit Nodes.

- Project: metadata, PIs and members with how each has access, sub-groups, collaborations, and for staff access groups and notes.
- Group: metadata, users with how each has access, member of, access. A non-staff owner now sees a group's Details page; the Metadata tab and page are staff only.
- User: Name and NetID on one line, then email, phones, position, primary project, flags, then projects, groups and submit nodes.

**Decided by:** HIL (user), 2026-12-07: "The current details page moves to a new `Metadata` page. We do this for Projects, Groups, Users, etc. The details is a read only place to consume information on that entity. You can click to the other navigation places to go to their respective edit pages. All the entities information should be available on the details page, add clickable headers for fast navigation." Claude chose the sections and the fields in them, read "clickable headers" as headings that link to the edit pages, and left the group's History off its Details page.

**Why:** A read-only landing page shows a record in one place; editing stays on the pages that already do it.

**Impact:** Supersedes [No Details tab for non-staff group administrators](#no-details-tab-for-non-staff-group-administrators): group owners see a read-only Details page, and `/groups/metadata/` sends non-staff to it. Deviates from the design's single project page layout.

**Tags:** [ui, projects, groups, users, addition, hil]

## Members pages split groups and users

**Design says:** "The members view is a table of every user with access through the group."

**What was done:** Members has no sub-pages. The Members page of a project, group or project PIs lists direct members only: a Groups table with an "Add group" form (staff only) above a Users table with an "Add user" form. The flat table of every user and how they have access is on the Details page. `/projects/members/users/` and `/groups/members/users/` redirect to the Details page (`IdRedirect`). The PIs page's direct view now lists direct PIs only; Details lists every PI. The Users table of a project's and (since 2026-12-10) a group's Members page later came to list every user in the group with how they got in ([details](#group-members-page-matches-the-project-members-page)).

**Decided by:** HIL (user), 2026-12-07: "Now the details page will have the flat users table. So members can just be the current direct page." and "have a separation between added groups and added users. Two tables? Update: Do this. Don't show the groups table if the user is a manager." Claude hid it from every non-staff viewer, since only staff change member groups now, and applied the same split to the PIs page. The user confirmed hiding it from PIs, adding that "managers" means effective members of the managers group, which includes PIs by default; nothing in this change special-cases PIs.

**Why:** Matches who may change what: owners add users, staff add groups.

**Impact:** Supersedes the single mixed table in [Member groups on every members table](#member-groups-on-every-members-table).

**Tags:** [ui, projects, groups, membership, clarification, hil]

## Primary project star stays staff-only

**Design says:** "A user keeps their primary project after removal from that project's group."

**What was done:** Nothing new in the API. The star on a project's Members page, and on a user's Projects page, calls `PATCH /users/{id}` with `primary_project_id`, which only staff may send and which changes no membership. Non-staff see the filled star on the primary project but cannot change it. The Details pages show the star read only.

**Decided by:** HIL (user), 2026-12-07. The feedback asked for a star that would also remove the user from their old primary project, through "a first class api". Asked whether non-staff should be able to do that, the user replied: "Only admins can make a new project someones primary. Also that should not change their membership to the previous group at all. Only update the primary_project on the user record".

**Why:** `PATCH /users/{id}` already does exactly that, audited.

**Impact:** The reviewer who could not set a primary project was most likely not staff; the star is not offered to them.

**Tags:** [api, ui, users, projects, clarification, hil]

## Empty Details sections are hidden

**Design says:** Silent.

**What was done:** A section of a project, group or user Details page is hidden once every table in it has loaded with no rows (`HideWhenEmpty`, reported by `StaticTable` and `ServerTable`). A section that shows a message instead of a table (no PI group, a deleted group, no access) stays, and so does the Metadata section. The group Access section's Projects and Submit nodes sub-tables hide on their own, but only on the Details page; the Access page still shows both. The user's Submit Nodes section, which is chips rather than a table, is hidden when there are none. A hidden section stays mounted, so it comes back when a refresh brings rows.

**Decided by:** HIL (user), 2026-12-07: "On the metadata page for the tables. If the table has no elements don't display it." Claude read "metadata page" as the Details pages, since the Metadata pages hold forms and no tables, and chose to hide the Submit Nodes chips too.

**Why:** Empty tables only add headings and "No …" lines to a page meant for reading.

**Impact:** UI only.

**Tags:** [ui, addition, hil]

## Managers get Projects instead of Groups

**Design says:** Silent on the project list for non-staff.

**What was done:** `GET /projects` is no longer staff only. Staff list every project; a signed-in non-staff user lists the projects they manage, meaning an effective member of the group that owns the project group (`membership.managed_projects_clause`). PIs are included because the pi group is in the managers group. Rows are the same `ProjectGetFull` that `GET /projects/{id}` already returns to them. Anyone else signed in gets an empty list; no login is a 403. `GET /me` gains `manages_projects`. The non-staff nav is Account, then Projects when `manages_projects`, then Application while the user is not active. Groups is gone from it. The Projects page is the staff table (Name, Staff, Status, Project URL, Last Contact), and its Add Project button is shown to staff only.

**Decided by:** HIL (user), 2026-12-07: "Can you show Managers the projects table instead of the groups table. That will cover all the groups they can manage." Asked, the user chose opening `GET /projects` over a new route and the staff columns, and set the nav: "Managers see projects instead of groups. Non managers just see their own account page and application if they aren't active."

**Why:** A project's Details page reaches its sub-groups and collaborations, which are the groups its managers administer.

**Impact:** Supersedes the non-staff "Your groups" page as a nav destination; `/groups/` still works by URL. Someone who owns a group outside any project no longer has a nav link to it.

**Tags:** [api, ui, projects, permissions, addition, hil]

## Project group pointers never change

**Design says:** Project: a pi group, a managers group and the project group, created with the project. Silent on repointing a project at other groups.

**What was done:** `ProjectPatch` no longer has `pi_group_id` or `project_group_id`, and a `PUT /projects/{id}` body naming either is a 422 for staff and PIs alike, rather than being silently ignored (`IMMUTABLE_PROJECT_FIELDS`, `ProjectPatch.reject_group_changes` in `core/schemas/projects.py`). `STAFF_ONLY_PROJECT_FIELDS` and the live-group check in `update_project` drop them. `POST /projects` still accepts existing groups at creation. UI: `ProjectForm` sends the two ids on create only and shows the PI Group and Project Group pickers read-only on edit, with "A project's groups cannot be changed". Tests that nulled a project's groups through the PUT now do it in the database (`conftest.clear_project_groups`, `_sql` in `test_membership.py`); `test_groups_cannot_be_changed` replaces `test_staff_pointer_change_must_name_a_live_group`.

**Decided by:** HIL (user), 2026-12-10: "Please remove the ability to change a projects PI and Member group from the API. This should never happen."

**Why:** Every class of project group (sub-groups, collaborations, access) and the managers group are found through these two pointers; repointing would orphan them.

**Impact:** A client sending the whole project back on edit must leave the two ids out. Deleting a group still nulls a project's pointer to it (`delete_group`), which is not an API change of the pointer. Supersedes part of [PI PUT field restriction](#pi-put-field-restriction).

**Tags:** [api, ui, projects, groups, deviation, hil]

## Create sub-groups and collaborations under a project

**Design says:** Silent; the classes come from the 2026-12-07 feedback (see [Project sub-groups, collaborations and access groups](#project-sub-groups-collaborations-and-access-groups)).

**What was done:** `POST /projects/{id}/sub_groups` and `POST /projects/{id}/collaborations` take `ProjectGroupPost` (`display_name`, optional `unix_name`, `unix_gid`, `description`, `user_ids`, `group_ids`) and return the new `GroupGet` with 201. Both create a group owned by the managers group (the project group's owner); a sub-group is then added as a direct member of the project group; the users and groups become direct members of the new group (`access.create_project_group`). The `group_created` audit entry has `created_for: {"entity": "project", "entity_id": <id>, "role": "sub_group" | "collaboration"}`. `project_collaborations` now leaves out every group in the project group at any depth, so `GET /collaborations` no longer lists sub-groups, and the UI's Collaborations table drops the filtering it did for that. Tests: `TestProjectGroupClasses` in `test_projects.py`.

**Decided by:** HIL (user), 2026-12-10: "add endpoints to create a sub_group, and a collaboration that live under a project. Each should take a optional list of user and group ids as initial members. ... a sub-group is owned by the projects managers and is a member of the project members. A Collaboration is owned by the project managers but not a sub-group."

**Why:** Until now staff built these by hand from `POST /groups` and membership calls. The collaborations list change brings the API in line with the definition the user gave on 2026-12-07 and repeated here.

**Impact:** A managers-owned group in the project group is now only in Sub-groups, not in both tables. No UI for creating them yet.

**Tags:** [api, ui, projects, groups, addition, hil]

## Project sub-group and collaboration create details

**Design says:** Silent.

**What was done:** Both routes are staff only. The body also takes `unix_name` and `unix_gid` as `POST /groups` does (a `unix_gid` needs a `unix_name`). A repeated id is added once. The request is one transaction: an unknown user or group (404) or a membership cycle (400, e.g. the project group inside its own sub-group) creates nothing. A project with no project group, or whose project group has no owner, gets 400.

**Decided by:** Autonomous (Claude). Staff only follows the user's 2026-12-07 "Only staff create groups" and "staff mutate member groups"; the rest the user was not asked about.

**Why:** Matching `POST /groups` keeps one way to make a unix group; all-or-nothing avoids half-built groups.

**Alternatives considered:** Letting the project's managers create them, since they own the result; not done without the user's say, as it reverses the 2026-12-07 rule.

**Impact:** PIs and managers still ask staff for new sub-groups and collaborations.

**Tags:** [api, projects, groups, permissions, clarification, autonomous]

## Recursive user removal

**Design says:** Silent; removal is one direct membership at a time.

**What was done:** `DELETE /groups/{id}/members/users/{user_id}/recursive`, allowed to anyone who administers the group (`check_can_administer_group`). It removes the user's direct membership of the group and of every group below it at any depth (`descendant_group_ids`) that the caller administers, each through `remove_member` with its own `member_removed` audit entry, in one transaction (`membership.remove_user_from_group_tree`). It returns 200 with `GroupUserRemovalGet`: `removed_from` (groups) and `remaining_paths` / `remaining_path_names`, the `group_members_view` paths by which the user still reaches the group, empty when they no longer do. Tests: `TestRecursiveUserRemoval` in `test_projects.py`.

**Decided by:** HIL (user), 2026-12-10: "add a endpoint to DELETE a user from a group and all sub-groups if they can ... one button that I can call on the project members group that will remove them from that and the sub-group which I both manage."

**Why:** Removing someone from a project otherwise takes one call per group, and the plain remove only says where access still comes from.

**Impact:** No UI button yet. The existing single-group `DELETE /groups/{id}/members/users/{user_id}` is unchanged.

**Tags:** [api, membership, permissions, addition, hil]

## Recursive removal edge cases

**Design says:** Silent.

**What was done:** "If they can" is read as "groups the caller administers": staff administer all; others administer groups whose owner group they are an effective member of. Rights are checked for every group before any removal. A user with no direct membership in the tree is a 404; one whose memberships are all in groups the caller does not administer is a 403 naming those groups. The tree includes the project's pi group, because the pi group is a member of the project group. The pi group has no owner, so only staff remove someone from it, but a staff call on the project group does remove a PI from the pi group.

**Decided by:** The reading of "if they can" and the 403/404 answers: Autonomous (Claude), told to the user in chat. Keeping the pi group in the tree: HIL (user), 2026-12-10. Asked whether a staff call should skip the pi group, the user answered "No it shouldn't."

**Why:** It applies the ownership rule as it is, with no special case for PIs, as with managers.

**Alternatives considered:** Skipping the pi group as the sub-groups list does; the user declined it.

**Impact:** Staff using this on a PI's row also end that person's PI role.

**Tags:** [api, membership, permissions, clarification, hil]

## Make an existing group a sub-group or collaboration

**Design says:** Silent; follows the 2026-12-07 class definitions.

**What was done:** `PUT /projects/{id}/sub_groups/{group_id}` makes the project's managers group the group's owner and adds the group as a direct member of the project group. `PUT /projects/{id}/collaborations/{group_id}` only sets the owner. Both return the group (200), are one transaction, and use `set_owner_group` and `add_member`, so they write `owner_group_changed` and `member_added` audit entries (`access.adopt_project_group`). A group that already has an owner is a 409, and nothing changes. Tests: `TestProjectGroupClasses` in `test_projects.py`.

**Decided by:** HIL (user), 2026-12-10: "add a way to make an existing group a project sub-group/collaboration. Make it a sub-group by making it a member and making the project managers its owner. Make it a collaboration by making the projects managers its owner. You can fail it the group already has a owner."

**Why:** Existing groups like `bhaskar_group` need to be brought under a project without being recreated, so their unix name and gid stay.

**Impact:** No UI yet.

**Tags:** [api, projects, groups, addition, hil]

## Adopting existing groups edge cases

**Design says:** Silent.

**What was done:** Both routes are staff only. A group that is already a direct member of the project group but has no owner becomes a sub-group by getting the owner alone. A group that is in the project group at any depth cannot become a collaboration (400), because the collaborations list leaves out sub-groups. The project's own groups are refused: the project and managers groups have owners (409), and the pi group, which has none, would make the managers group own its own owner (400 from `set_owner_group`'s loop check). An unknown or deleted group is a 404; a project without a managers group is a 400.

**Decided by:** Autonomous (Claude). The user was told in chat.

**Why:** Staff only matches the create routes and the "only staff change ownership" rule. The other answers keep a group in exactly one class.

**Impact:** To make a nested group a collaboration, staff first remove it from the project.

**Tags:** [api, projects, groups, permissions, clarification, autonomous]

## Existing group in the create project group dialog

**Design says:** Silent.

**What was done:** `CreateProjectGroupDialog` takes a fixed `kind` (was `initialKind` with a Kind radio): "Add sub-group" and "Add collaboration" on a project's Access page, and the members table's actions, each open their own dialog, titled "Add project sub-group" / "Add project collaboration". Two tabs, Existing group (the default) and New group, switch the body. Existing group is a group picker filtered to `owner_group_id=is.null` and submits `PUT /projects/{id}/sub_groups|collaborations/{group_id}`; the alert reads "Made <group> a project <kind>". New group is the create form as before. The tabs are hidden, and the dialog is New group only, when it is opened with users to add (from a members table selection), since adopting a group adds no users. After each success the dialog stays open on the same tab with its fields and users cleared, the group pickers' cached lists are revalidated so an adopted group drops out, and its Cancel button reads Close.

**Decided by:** HIL (user), 2026-12-10: "Can you add this to the UI? Add it to the Modal on the access page?", then "default to an existing group ... one for Sub-Group and one for collaboration. If they click the wrong button to open they can go back. Also instead of a radio use tabs to section between new or existing group." Then "keep the modal open until it is closed rather then close on success." The picker filter and hiding the tabs for preselected users: Autonomous (Claude), told to the user in chat.

**Why:** One dialog for both ways of giving a project a group. Filtering to unowned groups leaves out groups the API would refuse with 409, though the project's own pi group (no owner) is still listed and is refused with 400.

**Impact:** UI only.

**Tags:** [ui, projects, groups, addition, hil]

## Group members page matches the project members page

**Design says:** "The members view is a table of every user with access through the group."

**What was done:** `GroupMembersPanel`, on a group's Members page, no longer filters its Users table to direct members. Like `ProjectMembersTable`, it lists everyone in the group, shows the Access column (direct, through which groups, or both), lets only direct members be removed with the plain remove, and gives a user who is also in a member group the menu to remove them from the group and its member groups (`DELETE /groups/{id}/members/users/{user_id}/recursive`), also as a bulk action. The empty message is "No members". The Details page is unchanged.

**Decided by:** HIL (user), 2026-12-10: "I see in the project users you show all the members, even those just in the sub groups. Please use this same membership page for the groups page."

**Why:** One members page behaves the same for projects and groups.

**Impact:** Reverses, for groups, the "direct members only" Members page of [Members pages split groups and users](#members-pages-split-groups-and-users). UI only.

**Tags:** [ui, groups, membership, deviation, hil]

## Members pages are paged

**Design says:** Silent.

**What was done:** The project and group Members pages wrap their tables in `PagedTables pageSize={10}`, as the Details pages already did, so the Users table (and, for staff, the member groups table) pages in the browser once it has more than 10 rows. `StaticTable` gains `focus` / `onFocusShown`: given a row's key and index it turns to that row's page and calls back once it is rendered. `MembersTable` uses it for `?user=N`, replacing its scroll effect, which could not find a row on another page. "Select all" still selects every user, not just the shown page.

**Decided by:** HIL (user), 2026-12-10: "Please have the member tables paginated with a table size of 10 for both these pages." Paging to the highlighted user and selecting across pages: Autonomous (Claude), told to the user in chat.

**Why:** Long member lists push the page's controls far down. The highlight links from access chips must still land on the user.

**Impact:** UI only.

**Tags:** [ui, groups, projects, lists, addition, hil]

## Unix names must start with a letter or underscore

**Design says:** Silent on the format of unix names.

**What was done:** `unix_name_validator` (`userapp/core/schemas/groups.py`) now matches `[a-zA-Z_][a-zA-Z0-9_-]*` instead of `[a-zA-Z0-9_-]*`, so `""`, `1group` and `-group` get 422. The error message now says what is allowed. `test_add_invalid_group_name_start` covers it.

**Decided by:** HIL (user), 2026-12-11. Claude's review found that an empty name passed (and with a `unix_gid` would be exported by `GET /unix_groups`); the user replied "Fix the other 3 you found."

**Why:** The old pattern accepted an empty string, and its error message already claimed a name could not start with a digit. With the collaboration group carrying the lab's unix name, that name matters more.

**Impact:** Only new writes are checked. Any existing row whose name starts with a digit or hyphen still loads, but saving a change to that name will be refused. Staff may want to check existing data.

**Tags:** [api, groups, validation, deviation, hil]

## Adopting a group inside the PI or managers group is allowed

**Design says:** Silent. PIs decide who the managers are; managers decide who the members are.

**What was done:** Nothing. `adopt_project_group` checks for ownership loops, so the PI group itself is refused. It does not refuse a group that is already inside the PI group or the managers group. After such an adopt, the managers own that group and so can add people to it, which makes them PIs or managers.

**Decided by:** HIL (user), 2026-12-11. Claude's review raised it and proposed refusing such groups; the user replied "This is fine, this likely won't happen."

**Why:** Only staff can adopt, and a group with no owner inside the PI or managers group is not expected.

**Impact:** Staff should not adopt a group that is a member of a project's PI or managers group.

**Tags:** [api, projects, permissions, design-issue, hil]

## Members page dialog behaviours accepted as is

**Design says:** Silent.

**What was done:** Nothing changed. On the Members pages, creating a group from the bulk toolbar clears the selection, which unmounts the toolbar and so closes the "New group" dialog after the first group (the Access page dialog stays open). The "Remove from X" item in a user's remove menu deletes the direct membership at once; the "and its sub-groups" item still asks first.

**Decided by:** HIL (user), 2026-12-11, after Claude's review raised both: "I approve this" and "THis is also fine".

**Why:** The bulk flow usually creates one group for the selected users; the direct removal is the narrow, easily undone option.

**Impact:** UI only.

**Tags:** [ui, membership, clarification, hil]

## Compare groups endpoint

**Design says:** Nothing. The design has no comparison of groups; the closest is the members view's "how does each user have access" column.

**What was done:** `POST /groups/compare` with body `{"left": {...}, "right": {...}}` returns `{"only_left": [...], "both": [...], "only_right": [...]}`, each a list of users ordered by name then id (`compare_groups` in `userapp/api/routes/groups.py`, `compare_user_sets` and `users_of_set` in `userapp/core/services/membership.py`, schemas `UserSetPost`, `GroupComparePost`, `GroupCompareGet`; tests in `TestCompareGroups`, `userapp/api/tests/test_groups.py`).

**Decided by:** HIL (user), 2026-12-17: "update the API to add a compare groups feature so I can see who I am adding when I add a sub-group to a project".

**Why:** Adding a sub-group makes all of its effective members project members, and a collaboration is meant for people outside the project; staff need to see both before they commit.

**Impact:** Additive. The UI's add sub-group / collaboration dialog calls it with the project group on the right.

**Tags:** [api, groups, membership, addition, hil]

## Compare groups request and permission details

**Design says:** Nothing (see [Compare groups endpoint](#compare-groups-endpoint)).

**What was done:** Each side is a `UserSetPost`: the members of its `group_ids` together with its `user_ids`. A group's members are its effective members (`group_effective_members`), or with `"direct": true` only the users added to the group itself (`group_members`); repeated ids count once and an empty side is the empty set. A group that does not exist or is deleted, or a user that does not exist, is a 404 naming the first such id. Staff may compare anything; anyone else must administer every group either side names, or, naming users only, administer some group (`check_can_compare` in `userapp/api/routes/groups.py`). Users come back as `UserLookupGet` (id, name, netid, email1). It is a POST because each side carries two id lists.

**Decided by:** Autonomous (Claude). The user was not asked about the request shape, the permission or the fields returned. The route was first staff only; it was widened, and `direct` added, without asking, for the Access page warnings the user asked for on 2026-12-17 (see [Access page warns about sub-groups and collaborations](#access-page-warns-about-sub-groups-and-collaborations)).

**Why:** A set of users lets the dialog's "New group" tab compare the picked users before the group exists, and a set of groups covers the "Existing group" tab. `direct` answers "who is not directly in the project group" in one call. A group's administrators can already list its effective members, so comparing groups they administer shows them nothing new; the PIs and managers who see the Access page administer the project group and the managers' groups.

**Alternatives considered:** `GET /groups/{id}/compare/{other_id}` for two existing groups; it cannot describe a group still being created.

**Impact:** A group owner can compare groups they administer; staff can compare any. Tests: `TestCompareGroups` in `test_groups.py` and `test_project_administrators_compare_the_project_groups` in `test_projects.py`.

**Tags:** [api, groups, permissions, clarification, autonomous]

## Add project group dialog checks project membership

**Design says:** Nothing.

**What was done:** `CreateProjectGroupDialog` (UI repo, `src/components/CreateProjectGroupDialog/`) renders `ProjectMembershipCheck`, which calls `POST /groups/compare` with the candidate on the left (the picked existing group's id, or the users picked on the "New group" tab) and the project group on the right, and updates as the pick changes. Sub-group: a warning naming the users who are not project members yet (first 12, then "and N more"), or an info line when everyone already is. Collaboration: a warning when every user is already a project member, saying it may be meant as a sub-group. Nothing is shown for a group or pick with no users beyond a one-line note.

**Decided by:** HIL (user), 2026-12-17: "if you are adding a sub-group with someone not already in the project you notify the user and vice versa if you are adding a collaboration where everyone is in the project."

**Why:** A sub-group silently grants project access to all its effective members; a collaboration made only of project members adds nothing a sub-group would not.

**Impact:** UI only, on the project Access page's dialogs and the Members page's bulk "New group" dialog, which share the component. Staff only, as the dialog is.

**Tags:** [ui, projects, groups, membership, addition, hil]

## Project membership notices do not block

**Design says:** Nothing.

**What was done:** The notices are `Alert`s inside the dialog; the add button stays enabled and needs no confirmation. A collaboration where some users are outside the project shows an info line ("N users of M are outside the project and will not become project members. K are already project members."). A failed comparison shows a one-line error and does not stop the add.

**Decided by:** Autonomous (Claude). The user asked to be notified and was not asked whether the notice should block.

**Why:** Both situations can be intended (a sub-group created to bring new people in; a collaboration made in advance of outsiders joining), so the dialog informs rather than gates.

**Alternatives considered:** A confirmation step or checkbox before adding; heavier than "notify" asked for.

**Impact:** Staff can still add either kind of group in one click; make the warnings blocking if mistakes keep happening.

**Tags:** [ui, projects, membership, clarification, autonomous]

## Access page warns about sub-groups and collaborations

**Design says:** Nothing.

**What was done:** In the UI repo, `ProjectGroupWarning` (`src/components/ProjectGroupsPanel/ProjectGroupWarning.tsx`) sits beside each name in the Sub-Groups and Collaborations tables (`ProjectGroupsPanel.tsx`). A sub-group is compared (`POST /groups/compare`) with the project group's direct users (`direct: true`) and warns when any of its users is not one of them. A collaboration is compared with the project group's effective members and warns when it has users and all of them are project members. Hovering the icon shows a summary and the first six names. Clicking opens a dialog that explains the problem and offers fixes:
- Sub-group: a checklist of the flagged users (all selected) with "Add N users to the project", which adds each as a direct member of the project group (`POST /groups/{project_group_id}/members`); and "Convert to a collaboration", which removes the sub-group from the project group (`DELETE /groups/{project_group_id}/members/groups/{id}`), leaving it owned by the managers.
- Collaboration: the users, and "Make it a sub-group", which adds it to the project group (`POST /groups/{project_group_id}/members` with `group_id`).

**Decided by:** HIL (user), 2026-12-17: add a warning symbol on the Access page; for sub-groups "if there is a member of this group that is not directly in the project group", for collaborations "if all the members are in the project"; an on-hover info box; a click that presents "a longform with the ability to fix this by either adding those people to your project or converting to a collaboration", and for a warned collaboration "the ability to make it a sub-group".

**Why:** Access through a sub-group is easy to lose by accident (removing the sub-group, or the user from it), and a collaboration made only of project members is likely a sub-group by mistake.

**Impact:** One compare request per sub-group and collaboration row each time the page loads. Uses the widened compare permission (see [Compare groups request and permission details](#compare-groups-request-and-permission-details)).

**Tags:** [ui, projects, groups, membership, addition, hil]

## Access page warning rules and fix limits

**Design says:** Nothing.

**What was done:**
- "Directly in the project group" means a direct user member of the project group. Users who reach the project through the PI group or another sub-group count as not direct, so a sub-group containing a PI is flagged.
- The warning is computed for viewers who may compare: staff, and for a sub-group or collaboration owned by the managers group, the PIs and managers. Others see no icon.
- "Add to the project" is open to everyone who sees the dialog (they administer the project group). "Convert to a collaboration" and "Make it a sub-group" add or remove a member group, which only staff may do; others see why instead of a button.
- Convert is offered only for a sub-group that is a direct member of the project group and owned by the managers group: a nested sub-group would have to leave its parent group, and one with another owner would drop out of the project entirely; the dialog says which.
- Fixes run with no further confirmation; the dialog closes after one succeeds and the tables, members and comparisons refresh.

**Decided by:** Autonomous (Claude). The user was not asked about these points.

**Why:** The literal rule matches what the user wrote and is simple to explain; the limits follow the existing member-group permission rule (owners add users, only staff add or remove member groups).

**Alternatives considered:** Counting any project access outside this sub-group (PI group, other sub-groups) as fine, which would only flag users whose access depends on this sub-group alone; it would need a path-aware comparison.

**Impact:** PIs inside a sub-group raise the warning; if that is noise, switch the rule to the alternative. Staff should confirm that converting needs no extra confirmation, since it can remove project access.

**Tags:** [ui, projects, membership, permissions, clarification, autonomous]

## Groups carry a member count

**Design says:** Silent on showing group sizes.

**What was done:** `Group.member_count` is a `query_expression` in `userapp/core/models/tables.py`: a correlated `count(distinct user_id)` over `group_effective_members`, loaded only through `with_member_count` by `GET /groups`, `GET /groups/{id}`, `/projects/{id}/sub_groups` and `/projects/{id}/collaborations`. Everywhere else `GroupGet.member_count` is null. The UI shows it as a Members column on the staff Groups list (not sortable) and on the Access page's Sub-Groups and Collaborations tables. The non-staff "Your groups" table reads a different view and has no count.

**Decided by:** HIL (user). The user asked: "CAn we add number of members to the group table?" Counting effective (not direct) members and putting the count on every group response were Claude's choices.

**Why:** Effective members are the users who actually get the group's access; one field on GroupGet serves every table without a request per row.

**Alternatives considered:** A column property loaded with every group; a performance audit showed it would run inside membership writes under the global lock and make a managed sync quadratic in its size. Direct members only.

**Impact:** The four routes run one indexed subquery per group returned; the count reads every effective-member row (user × path) of the group. The count is not sortable. Tests: `test_groups_count_distinct_effective_members`, `test_sub_groups_and_collaborations_carry_member_counts`.

**Tags:** [api, ui, membership, addition, hil]

## Set-based bulk membership changes

**Design says:** Silent on how bulk membership changes are executed.

**What was done:** `membership.add_users` and `membership.remove_users` change many users' direct membership of one group in a fixed number of statements: one membership insert or delete, one audit insert (`audit.log_many`, one entry per user, recorded as `log()` records it) and one effective-membership statement (`unnest`/`= ANY` over the user ids). The managed sync, project creation with `pi_ids` and project sub-group or collaboration creation with `user_ids` use them. `delete_group` removes the group's memberships and logs them, and the owner changes of the groups it owned, in one statement each. `add_member` no longer reloads the new row; the three routes that return it call `membership.load_member`, which loads the member user without the user's own relationships.

**Decided by:** HIL (user). After a performance audit the user said: "Go forward with the fixes proposed we can hit the other bits at another time."

**Why:** Each user cost about 15–25 round trips under the global membership lock, so a 1,000-user sync blocked every other membership writer for its whole run.

**Impact:** A bulk call that names a user already in the group (add) or not in it (remove) fails as a whole with 409 or 404 and changes nothing. The membership lock is still global; it is now held for a handful of statements per bulk call.

**Tags:** [api, membership, performance, addition, hil]

## Lighter loads on hot paths

**Design says:** Silent.

**What was done:** Places that loaded full `User` rows, with their five eagerly loaded relationships, only to read a few columns now load columns only or skip those relationships:
- `compare_user_sets` selects id, name, netid and email1, binding the ids as one array parameter.
- The PI and group owner user lookup (`GET /users` for non-staff) uses `noload('*')` and returns at most 200 users a page.
- The project permission checks (`security._get_project_or_404`, also used by the projects routes) leave `staff1_user`/`staff2_user` lazy, so a later query with load options still fills them in.
- The managed project sync loads the listed users in one query.
- Audit log reads load the actor and member user without their relationships, and the existence checks select ids only.

`UserSetPost` caps `group_ids` at 100 and `user_ids` at 5,000.

**Decided by:** HIL (user), as in [Set-based bulk membership changes](#set-based-bulk-membership-changes). The 100 and 5,000 caps and the 200-user lookup page are Claude's numbers.

**Why:** These loads added about 10–20 queries to requests that used none of the data.

**Impact:** A non-staff `GET /users?page_size=500` returns 200 rows; X-Total-Count is unchanged. A compare with more than 100 groups or 5,000 users on a side is a 422.

**Tags:** [api, performance, permissions, addition, hil]

## Audit log indexes for group history

**Design says:** Silent on audit_log indexes.

**What was done:** Migration `d8f2b6a4c1e7` adds partial indexes `ix_audit_log_member_group_id` and `ix_audit_log_caused_by`. `get_group_audit_log` resolves the group's deletion entries first and matches `caused_by` against those ids.

**Decided by:** HIL (user), as in [Set-based bulk membership changes](#set-based-bulk-membership-changes).

**Why:** Only `group_id` was indexed, so a group's history scanned the whole log twice per page (rows and count).

**Impact:** The dev database has about 4,000 entries, where any plan is fast, so the gain was not measured there. The log still grows without limit; retention is not addressed.

**Tags:** [api, audit, performance, addition, hil]

## Membership view rewrite not shipped

**Design says:** Silent; the performance audit proposed rewriting the views that join `SELECT DISTINCT group_id, user_id FROM group_effective_members` to use `EXISTS`.

**What was done:** Nothing; the views are unchanged. The rewrite was measured on the dev database (25,557 effective rows, 8,649 users, 1,341 projects) with EXPLAIN ANALYZE in a read-only transaction, and returned the same rows as the current views:

| Query | Current | `EXISTS` | `LATERAL` per project |
|---|---|---|---|
| `joined_projects` for one project | 15–24 ms | 34 ms | 3 ms |
| `joined_projects` for 100 users | 21–30 ms | 35 ms | 15 ms |
| `joined_projects` for one user | 1.4 ms | — | 9.5 ms |
| `pi_projects` for 100 users | 18 ms | 39 ms | — |
| `user_submit_nodes` for 100 users | 1 ms | 25 ms | — |

The planner turned `EXISTS` into the same aggregate over the whole table and also made the `is_pi` check a full scan.

**Decided by:** Autonomous (Claude). The user approved the fix before it was measured; dropping it was not discussed.

**Why:** `EXISTS` was slower on every case measured. A `LATERAL` form speeds up a project's user list but slows the single-user load that `/me` and user pages make.

**Alternatives considered:** `LATERAL` per project in the view; filtering on the project group id so the planner pushes it into the subquery (it did, but then hashed every user, about 14 ms).

**Impact:** Project user lists still read the whole effective-members table, about 15–25 ms at the current size and growing linearly with it. A query for project user lists that does not go through the view, using the `LATERAL` shape, would cut that to a few milliseconds without touching single-user loads. Staff should confirm whether that is worth doing.

**Tags:** [api, performance, views, omission, autonomous]

