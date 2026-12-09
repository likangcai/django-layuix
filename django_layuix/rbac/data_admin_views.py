# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : data_admin_views.py
# -----------------------------
"""部门、岗位、地区和会员等级管理 API。"""
from django.utils.translation import gettext_lazy as _
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.views.decorators.csrf import csrf_exempt

from .models import Department, JobLevel, MemberLevel, Position, PositionAssignment, Region
from .pagination import get_int_setting, paginate_queryset
from .permissions import api_login_required, api_permission_required, has_permission
from .serializers import field_whitelisted
from .views import error_response, fmt_time, get_request_body, success_response


def _guard_queryset(request, queryset, resource, action='view'):
    """统一接入行级 ABAC 与角色数据范围。拒绝时返回 ``(None, 403 响应)``。"""
    from .abac import apply_runtime_policies

    rows, decision = apply_runtime_policies(queryset, request, resource, action)
    if rows is None:
        return None, error_response(_('无权限'), 403)
    return rows, None


def _guard_action(request, resource, action):
    """校验无具体记录上下文的动作（新建、导入等）是否被全局 ABAC 策略拒绝。"""
    from .abac import apply_runtime_policies

    _, decision = apply_runtime_policies(None, request, resource, action)
    if not decision.allowed:
        return error_response(_('无权限'), 403)
    return None


def _guard_instance(request, obj, resource, action):
    """校验单条记录是否通过运行时策略。"""
    from .abac import apply_runtime_policies

    if obj is None:
        return error_response(_('记录不存在'), 404)
    rows, decision = apply_runtime_policies(
        type(obj).objects.filter(pk=obj.pk), request, resource, action
    )
    if rows is None or not decision.allowed or not rows.exists():
        return error_response(_('无权限'), 403)
    return None


def _as_bool(value, default=False):
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        return value
    return str(value).lower() in ('1', 'true', 'yes', 'on', 'active')


def _int_value(value, default=0, minimum=None, maximum=None):
    try:
        result = int(value if value not in (None, '') else default)
    except (TypeError, ValueError):
        raise ValueError('必须是整数')
    if minimum is not None and result < minimum:
        raise ValueError('不能小于 %s' % minimum)
    if maximum is not None and result > maximum:
        raise ValueError('不能大于 %s' % maximum)
    return result


def _parent_for(model, instance, parent_id):
    if parent_id in (None, ''):
        return None
    try:
        parent = model.objects.select_related('parent').get(pk=int(parent_id))
    except (TypeError, ValueError, model.DoesNotExist):
        raise ValueError('上级记录不存在')
    cursor = parent
    while cursor is not None:
        if instance is not None and cursor.pk == instance.pk:
            raise ValueError('上级不能是自身或其子级')
        cursor = cursor.parent
    return parent


def _descendant_ids(model, node_id, include_self=True):
    """返回节点及其所有后代 ID，用于树筛选的服务端分页。"""
    try:
        root_id = int(node_id)
    except (TypeError, ValueError):
        return set()
    if not model.objects.filter(pk=root_id).exists():
        return set()
    result = {root_id} if include_self else set()
    frontier = [root_id]
    while frontier:
        children = list(model.objects.filter(
            parent_id__in=frontier
        ).values_list('pk', flat=True))
        children = [pk for pk in children if pk not in result]
        result.update(children)
        frontier = children
    return result


def _department_payload(obj):
    return {
        'id': obj.pk,
        'name': obj.name,
        'code': obj.code,
        'type': obj.type,
        'type_display': obj.get_type_display(),
        'parent_id': obj.parent_id,
        'parent_name': obj.parent.name if obj.parent_id else '',
        'leader': obj.leader,
        'phone': obj.phone,
        'email': obj.email,
        'sort': obj.sort,
        'status': obj.status,
        'note': obj.note,
        'create_time': fmt_time(obj.create_time),
        'update_time': fmt_time(obj.update_time),
    }


def _position_payload(obj):
    return {
        'id': obj.pk,
        'name': obj.name,
        'code': obj.code,
        'job_level_id': obj.job_level_id,
        'job_level_name': getattr(obj.job_level, 'name', ''),
        'sort': obj.sort,
        'status': obj.status,
        'note': obj.note,
        'create_time': fmt_time(obj.create_time),
        'update_time': fmt_time(obj.update_time),
    }


def _region_payload(obj):
    return {
        'id': obj.pk,
        'name': obj.name,
        'code': obj.code,
        'level': obj.level,
        'level_display': obj.get_level_display(),
        'parent_id': obj.parent_id,
        'parent_name': obj.parent.name if obj.parent_id else '',
        'sort': obj.sort,
        'status': obj.status,
        'note': obj.note,
        'create_time': fmt_time(obj.create_time),
        'update_time': fmt_time(obj.update_time),
    }


def _region_descendant_ids(root_id):
    """按 parent_id 递归收集节点及全部后代，避免依赖行政编码前缀。"""
    ids = {root_id}
    frontier = [root_id]
    while frontier:
        children = list(
            Region.objects.filter(parent_id__in=frontier).values_list('id', flat=True)
        )
        frontier = [pk for pk in children if pk not in ids]
        ids.update(frontier)
    return ids


def _region_ancestors(rows):
    """补齐当前分页行的祖先节点，供 treeTable 还原上下级关系。"""
    ancestor_ids = set()
    for row in rows:
        current = row.get('parent_id')
        seen = set()
        while current and current not in seen:
            seen.add(current)
            ancestor_ids.add(current)
            current = Region.objects.filter(pk=current).values_list(
                'parent_id', flat=True
            ).first()
    if not ancestor_ids:
        return []
    ancestors = Region.objects.filter(pk__in=ancestor_ids).select_related('parent')
    return [_region_payload(item) for item in ancestors]


def _member_level_payload(obj):
    return {
        'id': obj.pk,
        'name': obj.name,
        'code': obj.code,
        'min_points': obj.min_points,
        'discount': float(obj.discount or 0),
        'icon': obj.icon,
        'sort': obj.sort,
        'status': obj.status,
        'description': obj.description,
        'create_time': fmt_time(obj.create_time),
        'update_time': fmt_time(obj.update_time),
    }


# ==================== 部门 ====================

@csrf_exempt
@api_login_required
@api_permission_required('dept:view')
@field_whitelisted('rbac.Department')
def department_list(request):
    """GET /api/rbac/departments/ - 获取部门列表。"""
    queryset = Department.objects.select_related('parent')
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
            | Q(leader__icontains=keyword) | Q(phone__icontains=keyword)
            | Q(email__icontains=keyword)
        )
    status = request.GET.get('status')
    if status not in (None, ''):
        queryset = queryset.filter(status=_as_bool(status))
    node_id = request.GET.get('node_id')
    if node_id not in (None, ''):
        queryset = queryset.filter(pk__in=_descendant_ids(Department, node_id))
    queryset, denied = _guard_queryset(request, queryset, 'rbac.Department', 'view')
    if denied:
        return denied
    queryset = queryset.order_by('sort', 'id')
    if request.GET.get('all') == '1':
        rows = [_department_payload(row) for row in queryset]
        return success_response({
            'list': rows, 'total': len(rows), 'page': 1, 'page_size': len(rows),
        })
    return success_response(paginate_queryset(queryset, request, _department_payload))


@csrf_exempt
@api_login_required
@api_permission_required('dept:add')
def department_create(request):
    """POST /api/rbac/departments/create/ - 创建部门。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    denied = _guard_action(request, Department, 'add')
    if denied:
        return denied
    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    code = str(body.get('code') or '').strip()
    if not name or not code:
        return error_response(_('部门名称和编码不能为空'), 400)
    try:
        department_type = _int_value(body.get('type'), 3, 1, 4)
        sort = _int_value(body.get('sort'), 0, 0, 999999)
        parent = _parent_for(Department, None, body.get('parent_id'))
        email = str(body.get('email') or '').strip()
        if email:
            validate_email(email)
        with transaction.atomic():
            obj = Department.objects.create(
                name=name[:150], code=code[:64], type=department_type,
                parent=parent, leader=str(body.get('leader') or '')[:50],
                phone=str(body.get('phone') or '')[:30], email=email,
                sort=sort, status=_as_bool(body.get('status'), True),
                note=str(body.get('note') or '')[:255],
            )
    except ValidationError:
        return error_response(_('邮箱格式不正确'), 400)
    except ValueError as exc:
        return error_response(str(exc), 400)
    except IntegrityError:
        return error_response(_('部门编码已存在'), 400)
    return success_response({'id': obj.pk}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('dept:view')
@field_whitelisted('rbac.Department')
def department_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/departments/<id>/ - 查询、更新或删除部门。"""
    try:
        obj = Department.objects.select_related('parent').get(pk=pk)
    except Department.DoesNotExist:
        return error_response(_('部门不存在'), 404)
    denied = _guard_instance(
        request, obj, 'rbac.Department',
        {'GET': 'view', 'PUT': 'edit', 'DELETE': 'delete'}.get(request.method, 'view'),
    )
    if denied:
        return denied

    if request.method == 'GET':
        return success_response(_department_payload(obj))

    if request.method == 'PUT':
        if not has_permission(request.user, 'dept:edit', request):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        name = str(body.get('name') or obj.name).strip()
        code = str(body.get('code') or obj.code).strip()
        if not name or not code:
            return error_response(_('部门名称和编码不能为空'), 400)
        try:
            parent = _parent_for(
                Department, obj, body.get('parent_id') if 'parent_id' in body else obj.parent_id
            )
            department_type = _int_value(
                body.get('type') if 'type' in body else obj.type, obj.type, 1, 4
            )
            sort = _int_value(
                body.get('sort') if 'sort' in body else obj.sort, obj.sort, 0, 999999
            )
            email = str(body.get('email') if 'email' in body else obj.email).strip()
            if email:
                validate_email(email)
            with transaction.atomic():
                obj.name = name[:150]
                obj.code = code[:64]
                obj.type = department_type
                obj.parent = parent
                obj.leader = str(body.get('leader') if 'leader' in body else obj.leader)[:50]
                obj.phone = str(body.get('phone') if 'phone' in body else obj.phone)[:30]
                obj.email = email
                obj.sort = sort
                obj.status = _as_bool(
                    body.get('status') if 'status' in body else obj.status, obj.status
                )
                obj.note = str(body.get('note') if 'note' in body else obj.note)[:255]
                obj.save()
        except ValidationError:
            return error_response(_('邮箱格式不正确'), 400)
        except ValueError as exc:
            return error_response(str(exc), 400)
        except IntegrityError:
            return error_response(_('部门编码已存在'), 400)
        return success_response(msg=_('更新成功'))

    if request.method == 'DELETE':
        if not has_permission(request.user, 'dept:delete', request):
            return error_response(_('无权限'), 403)
        if obj.children.exists():
            return error_response(_('请先删除下级部门'), 400)
        obj.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


# ==================== 岗位 ====================

@csrf_exempt
@api_login_required
@api_permission_required('position:view')
@field_whitelisted('rbac.Position')
def position_list(request):
    """GET /api/rbac/positions/ - 获取岗位列表。"""
    queryset = Position.objects.all()
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
        )
    status = request.GET.get('status')
    if status not in (None, ''):
        queryset = queryset.filter(status=_as_bool(status))
    queryset, denied = _guard_queryset(request, queryset, 'rbac.Position', 'view')
    if denied:
        return denied
    return success_response(paginate_queryset(
        queryset.order_by('sort', 'id'), request, _position_payload
    ))


@csrf_exempt
@api_login_required
@api_permission_required('position:add')
def position_create(request):
    """POST /api/rbac/positions/create/ - 创建岗位。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    denied = _guard_action(request, Position, 'add')
    if denied:
        return denied
    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    code = str(body.get('code') or '').strip()
    if not name or not code:
        return error_response(_('岗位名称和编码不能为空'), 400)
    try:
        sort = _int_value(body.get('sort'), 0, 0, 999999)
        job_level = JobLevel.objects.filter(pk=body.get('job_level_id')).first() if body.get('job_level_id') else None
        with transaction.atomic():
            obj = Position.objects.create(
                name=name[:150], code=code[:64], sort=sort, job_level=job_level,
                status=_as_bool(body.get('status'), True),
                note=str(body.get('note') or '')[:255],
            )
    except ValueError as exc:
        return error_response(str(exc), 400)
    except IntegrityError:
        return error_response(_('岗位编码已存在'), 400)
    return success_response({'id': obj.pk}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('position:view')
@field_whitelisted('rbac.Position')
def position_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/positions/<id>/ - 查询、更新或删除岗位。"""
    try:
        obj = Position.objects.get(pk=pk)
    except Position.DoesNotExist:
        return error_response(_('岗位不存在'), 404)
    denied = _guard_instance(
        request, obj, 'rbac.Position',
        {'GET': 'view', 'PUT': 'edit', 'DELETE': 'delete'}.get(request.method, 'view'),
    )
    if denied:
        return denied

    if request.method == 'GET':
        return success_response(_position_payload(obj))

    if request.method == 'PUT':
        if not has_permission(request.user, 'position:edit', request):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        name = str(body.get('name') or obj.name).strip()
        code = str(body.get('code') or obj.code).strip()
        if not name or not code:
            return error_response(_('岗位名称和编码不能为空'), 400)
        try:
            obj.name = name[:150]
            obj.code = code[:64]
            job_level_raw = body.get('job_level_id') if 'job_level_id' in body else obj.job_level_id
            obj.job_level = JobLevel.objects.filter(pk=job_level_raw).first() if job_level_raw else None
            obj.sort = _int_value(
                body.get('sort') if 'sort' in body else obj.sort, obj.sort, 0, 999999
            )
            obj.status = _as_bool(
                body.get('status') if 'status' in body else obj.status, obj.status
            )
            obj.note = str(body.get('note') if 'note' in body else obj.note)[:255]
            obj.save()
        except ValueError as exc:
            return error_response(str(exc), 400)
        except IntegrityError:
            return error_response(_('岗位编码已存在'), 400)
        return success_response(msg=_('更新成功'))

    if request.method == 'DELETE':
        if not has_permission(request.user, 'position:delete', request):
            return error_response(_('无权限'), 403)
        obj.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


# ==================== 地区 ====================

@csrf_exempt
@api_login_required
@api_permission_required('region:view')
def region_list(request):
    """GET /api/rbac/regions/ - 获取地区列表。_region_payload 是该大集合的显式响应白名单；通用装饰器会对 4 万行重复序列化。page 参数启用服务端分页，省略时保持旧版全量响应。"""
    queryset = Region.objects.select_related('parent')
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__startswith=keyword)
        )
    exclude_id = request.GET.get('exclude_id')
    if exclude_id not in (None, ''):
        try:
            queryset = queryset.exclude(pk=int(exclude_id))
        except (TypeError, ValueError):
            return error_response(_('exclude_id 必须是整数'), 400)
    exclude_prefix = str(request.GET.get('exclude_prefix') or '').strip()
    if exclude_prefix:
        queryset = queryset.exclude(code__startswith=exclude_prefix)
    status = request.GET.get('status')
    if status not in (None, ''):
        queryset = queryset.filter(status=_as_bool(status))
    max_level = request.GET.get('max_level')
    if max_level not in (None, ''):
        try:
            queryset = queryset.filter(level__lte=int(max_level))
        except (TypeError, ValueError):
            return error_response(_('max_level 必须是整数'), 400)
    level = request.GET.get('level')
    if level not in (None, ''):
        try:
            queryset = queryset.filter(level=int(level))
        except (TypeError, ValueError):
            return error_response(_('level 必须是整数'), 400)

    node_id = request.GET.get('node_id')
    if node_id not in (None, ''):
        try:
            node = Region.objects.get(pk=int(node_id))
        except (TypeError, ValueError, Region.DoesNotExist):
            return error_response(_('地区节点不存在'), 400)
        if _as_bool(request.GET.get('only_direct')):
            queryset = queryset.filter(parent_id=node.id)
        else:
            queryset = queryset.filter(pk__in=_region_descendant_ids(node.id))

    queryset, denied = _guard_queryset(request, queryset.order_by('sort', 'id'), 'rbac.Region', 'view')
    if denied:
        return denied
    payload = paginate_queryset(queryset, request, _region_payload)
    payload['ancestors'] = _region_ancestors(payload['list'])
    return success_response(payload)


@csrf_exempt
@api_login_required
@api_permission_required('region:view')
def region_tree(request):
    """GET /api/rbac/regions/tree/ - 返回省、市及直辖市区县树。"""
    # 树只需要省/市/区县三层，先收窄范围再做可见性过滤，避免全表 6 万+ 行进入 pk__in。
    tree_queryset = Region.objects.filter(level__lte=3).order_by('sort', 'id')
    visible, denied = _guard_queryset(request, tree_queryset, 'rbac.Region', 'view')
    if denied:
        return denied
    provinces = list(visible.filter(level=1))
    province_ids = [row.pk for row in provinces]
    cities = list(visible.filter(level=2, parent_id__in=province_ids))
    city_ids = [row.pk for row in cities]
    municipality_districts = list(visible.filter(level=3, parent_id__in=province_ids))
    district_parent_ids = {row.parent_id for row in municipality_districts}

    children = {province.pk: [] for province in provinces}
    for city in cities:
        children.setdefault(city.parent_id, []).append(city)
    for district in municipality_districts:
        children.setdefault(district.parent_id, []).append(district)

    def node(row):
        return {
            'id': row.pk, 'name': row.name, 'code': row.code,
            'level': row.level, 'status': row.status,
            'children': [node(child) for child in children.get(row.pk, [])],
        }

    roots = [
        node(province) for province in provinces
        if children.get(province.pk) or province.pk not in district_parent_ids
    ]
    return success_response({
        'list': roots,
        'total': len(provinces) + len(cities) + len(municipality_districts),
        'city_count': len(city_ids),
    })


@csrf_exempt
@api_login_required
@api_permission_required('region:add')
def region_create(request):
    """POST /api/rbac/regions/create/ - 创建地区。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    denied = _guard_action(request, Region, 'add')
    if denied:
        return denied
    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    code = str(body.get('code') or '').strip()
    if not name or not code:
        return error_response(_('地区名称和行政编码不能为空'), 400)
    try:
        level = _int_value(body.get('level'), 1, 1, 5)
        sort = _int_value(body.get('sort'), 0, 0, 999999)
        parent = _parent_for(Region, None, body.get('parent_id'))
        with transaction.atomic():
            obj = Region.objects.create(
                name=name[:150], code=code[:20], level=level, parent=parent,
                sort=sort, status=_as_bool(body.get('status'), True),
                note=str(body.get('note') or '')[:255],
            )
    except ValueError as exc:
        return error_response(str(exc), 400)
    except IntegrityError:
        return error_response(_('行政编码已存在'), 400)
    return success_response({'id': obj.pk}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('region:view')
@field_whitelisted('rbac.Region')
def region_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/regions/<id>/ - 查询、更新或删除地区。"""
    try:
        obj = Region.objects.select_related('parent').get(pk=pk)
    except Region.DoesNotExist:
        return error_response(_('地区不存在'), 404)
    denied = _guard_instance(
        request, obj, 'rbac.Region',
        {'GET': 'view', 'PUT': 'edit', 'DELETE': 'delete'}.get(request.method, 'view'),
    )
    if denied:
        return denied

    if request.method == 'GET':
        return success_response(_region_payload(obj))

    if request.method == 'PUT':
        if not has_permission(request.user, 'region:edit', request):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        name = str(body.get('name') or obj.name).strip()
        code = str(body.get('code') or obj.code).strip()
        if not name or not code:
            return error_response(_('地区名称和行政编码不能为空'), 400)
        try:
            parent = _parent_for(
                Region, obj, body.get('parent_id') if 'parent_id' in body else obj.parent_id
            )
            obj.name = name[:150]
            obj.code = code[:20]
            obj.level = _int_value(
                body.get('level') if 'level' in body else obj.level, obj.level, 1, 5
            )
            obj.parent = parent
            obj.sort = _int_value(
                body.get('sort') if 'sort' in body else obj.sort, obj.sort, 0, 999999
            )
            obj.status = _as_bool(
                body.get('status') if 'status' in body else obj.status, obj.status
            )
            obj.note = str(body.get('note') if 'note' in body else obj.note)[:255]
            obj.save()
        except ValueError as exc:
            return error_response(str(exc), 400)
        except IntegrityError:
            return error_response(_('行政编码已存在'), 400)
        return success_response(msg=_('更新成功'))

    if request.method == 'DELETE':
        if not has_permission(request.user, 'region:delete', request):
            return error_response(_('无权限'), 403)
        if obj.children.exists():
            return error_response(_('请先删除下级地区'), 400)
        obj.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


# ==================== 会员等级 ====================

def _job_level_payload(obj):
    return {
        'id': obj.pk,
        'name': obj.name,
        'code': obj.code,
        'level_order': obj.level_order,
        'description': obj.description,
        'sort': obj.sort,
        'status': obj.status,
        'create_time': fmt_time(obj.create_time),
        'update_time': fmt_time(obj.update_time),
    }


@csrf_exempt
@api_login_required
@api_permission_required('job_level:view')
@field_whitelisted('rbac.JobLevel')
def job_level_list(request):
    """GET /api/rbac/job-levels/ - 获取职级列表。"""
    queryset = JobLevel.objects.all()
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
        )
    status = request.GET.get('status')
    if status not in (None, ''):
        queryset = queryset.filter(status=_as_bool(status))
    queryset, denied = _guard_queryset(request, queryset, 'rbac.JobLevel', 'view')
    if denied:
        return denied
    return success_response(paginate_queryset(
        queryset.order_by('sort', 'id'), request, _job_level_payload
    ))


@csrf_exempt
@api_login_required
@api_permission_required('job_level:add')
def job_level_create(request):
    """POST /api/rbac/job-levels/create/ - 创建职级。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    denied = _guard_action(request, JobLevel, 'add')
    if denied:
        return denied
    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    code = str(body.get('code') or '').strip()
    if not name or not code:
        return error_response(_('等级名称和编码不能为空'), 400)
    try:
        with transaction.atomic():
            obj = JobLevel.objects.create(
                name=name[:150], code=code[:64],
                level_order=_int_value(body.get('level_order'), 0, 0, 9999),
                description=str(body.get('description') or '')[:255],
                sort=_int_value(body.get('sort'), 0, 0, 999999),
                status=_as_bool(body.get('status'), True),
            )
    except IntegrityError:
        return error_response(_('等级编码已存在'), 400)
    return success_response({'id': obj.pk}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('job_level:view')
@field_whitelisted('rbac.JobLevel')
def job_level_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/job-levels/<id>/ - 查询、更新或删除职级。"""
    obj = JobLevel.objects.filter(pk=pk).first()
    if obj is None:
        return error_response(_('记录不存在'), 404)
    denied = _guard_instance(
        request, obj, 'rbac.JobLevel',
        {'GET': 'view', 'PUT': 'edit', 'DELETE': 'delete'}.get(request.method, 'view'),
    )
    if denied:
        return denied
    if request.method == 'GET':
        return success_response(_job_level_payload(obj))
    if request.method == 'PUT':
        if not has_permission(request.user, 'job_level:edit', request):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        obj.name = str(body.get('name') or obj.name).strip()[:150]
        obj.code = str(body.get('code') or obj.code).strip()[:64]
        if not obj.name or not obj.code:
            return error_response(_('等级名称和编码不能为空'), 400)
        obj.level_order = _int_value(
            body.get('level_order') if 'level_order' in body else obj.level_order,
            obj.level_order, 0, 9999,
        )
        obj.description = str(
            body.get('description') if 'description' in body else obj.description
        )[:255]
        obj.sort = _int_value(
            body.get('sort') if 'sort' in body else obj.sort, obj.sort, 0, 999999
        )
        obj.status = _as_bool(
            body.get('status') if 'status' in body else obj.status, obj.status
        )
        try:
            obj.save()
        except IntegrityError:
            return error_response(_('等级编码已存在'), 400)
        return success_response(msg=_('更新成功'))
    if request.method == 'DELETE':
        if not has_permission(request.user, 'job_level:delete', request):
            return error_response(_('无权限'), 403)
        obj.delete()
        return success_response(msg=_('删除成功'))
    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_required('member_level:view')
@field_whitelisted('rbac.MemberLevel')
def member_level_list(request):
    """GET /api/rbac/member-levels/ - 获取会员等级列表。"""
    queryset = MemberLevel.objects.all()
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
        )
    status = request.GET.get('status')
    if status not in (None, ''):
        queryset = queryset.filter(status=_as_bool(status))
    queryset, denied = _guard_queryset(request, queryset, 'rbac.MemberLevel', 'view')
    if denied:
        return denied
    return success_response(paginate_queryset(
        queryset.order_by('sort', 'id'), request, _member_level_payload
    ))


@csrf_exempt
@api_login_required
@api_permission_required('member_level:add')
def member_level_create(request):
    """POST /api/rbac/member-levels/create/ - 创建会员等级。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    denied = _guard_action(request, MemberLevel, 'add')
    if denied:
        return denied
    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    code = str(body.get('code') or '').strip()
    if not name or not code:
        return error_response(_('等级名称和编码不能为空'), 400)
    try:
        min_points = _int_value(body.get('min_points'), 0, 0, 999999999)
        sort = _int_value(body.get('sort'), 0, 0, 999999)
        discount = Decimal(str(body.get('discount', 100) or 100))
        if discount < 0 or discount > 100:
            raise ValueError('折扣比例必须在 0 到 100 之间')
        with transaction.atomic():
            obj = MemberLevel.objects.create(
                name=name[:150], code=code[:64], min_points=min_points,
                discount=discount, icon=str(body.get('icon') or '')[:50],
                sort=sort, status=_as_bool(body.get('status'), True),
                description=str(body.get('description') or '')[:255],
            )
    except (ValueError, InvalidOperation) as exc:
        return error_response(str(exc), 400)
    except IntegrityError:
        return error_response(_('等级编码已存在'), 400)
    return success_response({'id': obj.pk}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('member_level:view')
@field_whitelisted('rbac.MemberLevel')
def member_level_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/member-levels/<id>/ - 查询、更新或删除会员等级。"""
    try:
        obj = MemberLevel.objects.get(pk=pk)
    except MemberLevel.DoesNotExist:
        return error_response(_('会员等级不存在'), 404)
    denied = _guard_instance(
        request, obj, 'rbac.MemberLevel',
        {'GET': 'view', 'PUT': 'edit', 'DELETE': 'delete'}.get(request.method, 'view'),
    )
    if denied:
        return denied

    if request.method == 'GET':
        return success_response(_member_level_payload(obj))

    if request.method == 'PUT':
        if not has_permission(request.user, 'member_level:edit', request):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        name = str(body.get('name') or obj.name).strip()
        code = str(body.get('code') or obj.code).strip()
        if not name or not code:
            return error_response(_('等级名称和编码不能为空'), 400)
        try:
            discount = Decimal(str(
                body.get('discount') if 'discount' in body else obj.discount
            ))
            if discount < 0 or discount > 100:
                raise ValueError('折扣比例必须在 0 到 100 之间')
            obj.name = name[:150]
            obj.code = code[:64]
            obj.min_points = _int_value(
                body.get('min_points') if 'min_points' in body else obj.min_points,
                obj.min_points, 0, 999999999,
            )
            obj.discount = discount
            obj.icon = str(body.get('icon') if 'icon' in body else obj.icon)[:50]
            obj.sort = _int_value(
                body.get('sort') if 'sort' in body else obj.sort, obj.sort, 0, 999999
            )
            obj.status = _as_bool(
                body.get('status') if 'status' in body else obj.status, obj.status
            )
            obj.description = str(
                body.get('description') if 'description' in body else obj.description
            )[:255]
            obj.save()
        except (ValueError, InvalidOperation) as exc:
            return error_response(str(exc), 400)
        except IntegrityError:
            return error_response(_('等级编码已存在'), 400)
        return success_response(msg=_('更新成功'))

    if request.method == 'DELETE':
        if not has_permission(request.user, 'member_level:delete', request):
            return error_response(_('无权限'), 403)
        obj.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


# ==================== 导入 / 导出 / 批量操作 ====================

DATA_RESOURCES = {
    'departments': {
        'model': Department,
        'label': 'departments',
        'add_permission': 'dept:add',
        'edit_permission': 'dept:edit',
        'delete_permission': 'dept:delete',
        'view_permission': 'dept:view',
        'fields': (
            'name', 'code', 'type', 'parent_code', 'leader', 'phone',
            'email', 'sort', 'status', 'note',
        ),
    },
    'positions': {
        'model': Position,
        'label': 'positions',
        'add_permission': 'position:add',
        'edit_permission': 'position:edit',
        'delete_permission': 'position:delete',
        'view_permission': 'position:view',
        'fields': ('name', 'code', 'job_level_id', 'sort', 'status', 'note'),
    },
    'job_levels': {
        'model': JobLevel,
        'label': 'job-levels',
        'add_permission': 'job_level:add',
        'edit_permission': 'job_level:edit',
        'delete_permission': 'job_level:delete',
        'view_permission': 'job_level:view',
        'fields': ('name', 'code', 'level_order', 'description', 'sort', 'status'),
    },
    'regions': {
        'model': Region,
        'label': 'regions',
        'add_permission': 'region:add',
        'edit_permission': 'region:edit',
        'delete_permission': 'region:delete',
        'view_permission': 'region:view',
        'fields': (
            'name', 'code', 'level', 'parent_code', 'sort', 'status', 'note',
        ),
    },
    'member_levels': {
        'model': MemberLevel,
        'label': 'member-levels',
        'add_permission': 'member_level:add',
        'edit_permission': 'member_level:edit',
        'delete_permission': 'member_level:delete',
        'view_permission': 'member_level:view',
        'fields': (
            'name', 'code', 'min_points', 'discount', 'icon',
            'sort', 'status', 'description',
        ),
    },
}


def _resource_config(resource):
    config = DATA_RESOURCES.get(str(resource or '').strip())
    if not config:
        raise ValueError('不支持的数据类型')
    return config


def _export_row(resource, obj):
    if resource in ('departments', 'regions'):
        parent_code = obj.parent.code if obj.parent_id else ''
    else:
        parent_code = None
    if resource == 'departments':
        return {
            'name': obj.name, 'code': obj.code, 'type': obj.type,
            'parent_code': parent_code, 'leader': obj.leader,
            'phone': obj.phone, 'email': obj.email, 'sort': obj.sort,
            'status': 1 if obj.status else 0, 'note': obj.note,
        }
    if resource == 'positions':
        return {
            'name': obj.name, 'code': obj.code,
            'job_level_id': obj.job_level_id or '', 'sort': obj.sort,
            'status': 1 if obj.status else 0, 'note': obj.note,
        }
    if resource == 'job_levels':
        return {
            'name': obj.name, 'code': obj.code, 'level_order': obj.level_order,
            'description': obj.description, 'sort': obj.sort,
            'status': 1 if obj.status else 0,
        }
    if resource == 'regions':
        return {
            'name': obj.name, 'code': obj.code, 'level': obj.level,
            'parent_code': parent_code, 'sort': obj.sort,
            'status': 1 if obj.status else 0, 'note': obj.note,
        }
    return {
        'name': obj.name, 'code': obj.code, 'min_points': obj.min_points,
        'discount': str(obj.discount), 'icon': obj.icon, 'sort': obj.sort,
        'status': 1 if obj.status else 0, 'description': obj.description,
    }


@csrf_exempt
@api_login_required
def data_export(request):
    """GET /api/rbac/data-export/?resource=departments&format=csv|xlsx - 导出数据，支持 CSV 与 XLSX。"""
    import csv
    import io
    from datetime import date

    from django.http import HttpResponse

    try:
        resource = str(request.GET.get('resource') or '')
        config = _resource_config(resource)
    except ValueError as exc:
        return error_response(str(exc), 400)
    if not has_permission(request.user, config['view_permission'], request):
        return error_response(_('无权限'), 403)
    export_format = str(request.GET.get('format') or 'csv').lower()
    if export_format not in ('csv', 'xlsx'):
        return error_response(_('导出格式必须是 csv 或 xlsx'), 400)

    queryset = config['model'].objects.all()
    if resource in ('departments', 'regions'):
        queryset = queryset.select_related('parent')
    queryset, denied = _guard_queryset(request, queryset.order_by('sort', 'id'), config['model'], 'view')
    if denied:
        return denied
    filename = '%s-%s.%s' % (config['label'], date.today().isoformat(), export_format)
    if export_format == 'xlsx':
        try:
            from openpyxl import Workbook
        except ImportError:
            return error_response(_('服务器未安装 openpyxl，无法导出 Excel'), 500)
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet('data')
        sheet.append(config['fields'])
        for obj in queryset.iterator():
            row = _export_row(resource, obj)
            sheet.append([row.get(field, '') for field in config['fields']])
        output = io.BytesIO()
        workbook.save(output)
        response = HttpResponse(
            output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
    else:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=config['fields'], lineterminator='\n')
        writer.writeheader()
        for obj in queryset.iterator():
            writer.writerow(_export_row(resource, obj))
        response = HttpResponse(
            '\ufeff' + output.getvalue(),
            content_type='text/csv; charset=utf-8',
        )
    response['Content-Disposition'] = 'attachment; filename="%s"' % filename
    return response


@csrf_exempt
@api_login_required
def position_assignment_export(request):
    """GET /api/rbac/position-assignments/export/ - 导出任职历史 CSV / XLSX。"""
    import csv
    import io
    from datetime import date

    from django.http import HttpResponse

    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    if not has_permission(request.user, 'user:view', request):
        return error_response(_('无权限'), 403)

    export_format = str(request.GET.get('format') or 'csv').lower()
    if export_format not in ('csv', 'xlsx'):
        return error_response(_('导出格式必须是 csv 或 xlsx'), 400)

    queryset = PositionAssignment.objects.select_related(
        'user', 'position', 'changed_by'
    ).order_by('-start_date', '-id')
    user_id = str(request.GET.get('user_id') or '').strip()
    if user_id.isdigit():
        queryset = queryset.filter(user_id=int(user_id))
    try:
        date_from = date.fromisoformat(request.GET['date_from']) if request.GET.get('date_from') else None
        date_to = date.fromisoformat(request.GET['date_to']) if request.GET.get('date_to') else None
    except ValueError:
        return error_response(_('任职生效日期格式必须为 YYYY-MM-DD'), 400)
    if date_from:
        queryset = queryset.filter(start_date__gte=date_from)
    if date_to:
        queryset = queryset.filter(start_date__lte=date_to)

    fields = [
        'user_id', 'user_name', 'position_name', 'is_primary',
        'start_date', 'end_date', 'change_reason', 'changed_by_name',
    ]

    def row(item):
        return {
            'user_id': item.user_id,
            'user_name': getattr(item.user, 'username', ''),
            'position_name': item.position_name or getattr(item.position, 'name', ''),
            'is_primary': '是' if item.is_primary else '否',
            'start_date': item.start_date.isoformat() if item.start_date else '',
            'end_date': item.end_date.isoformat() if item.end_date else '',
            'change_reason': item.change_reason,
            'changed_by_name': getattr(item.changed_by, 'username', ''),
        }

    filename = 'position-assignments-%s.%s' % (date.today().isoformat(), export_format)
    if export_format == 'xlsx':
        try:
            from openpyxl import Workbook
        except ImportError:
            return error_response(_('服务器未安装 openpyxl，无法导出 Excel'), 500)
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet('position-assignments')
        sheet.append(fields)
        for item in queryset.iterator():
            values = row(item)
            sheet.append([values.get(field, '') for field in fields])
        output = io.BytesIO()
        workbook.save(output)
        response = HttpResponse(
            output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
    else:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        for item in queryset.iterator():
            writer.writerow(row(item))
        response = HttpResponse('\ufeff' + output.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="%s"' % filename
    return response


def _import_bool(value, default=True):
    if value in (None, ''):
        return default
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on', '启用', '是')


def _cell_text(value):
    import datetime as dt

    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return str(value).strip()


def _uploaded_rows(uploaded):
    import csv
    import io

    raw = uploaded.read()
    max_bytes = get_int_setting('LAYUIX_DATA_IMPORT_MAX_BYTES', 5 * 1024 * 1024)
    if len(raw) > max_bytes:
        raise ValueError('导入文件不能超过 %s 字节' % max_bytes)
    filename = str(getattr(uploaded, 'name', '') or '').lower()
    content_type = str(getattr(uploaded, 'content_type', '') or '').lower()
    if filename.endswith('.xlsx') or content_type.endswith(
        'spreadsheetml.sheet'
    ):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ValueError('服务器未安装 openpyxl，无法导入 Excel')
        try:
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            sheet = workbook.active
            iterator = sheet.iter_rows(values_only=True)
            headers = [_cell_text(value) for value in next(iterator)]
            if not any(headers):
                raise ValueError('Excel 缺少表头')
            rows = []
            for values in iterator:
                if not any(value not in (None, '') for value in values):
                    continue
                rows.append({
                    headers[index]: _cell_text(values[index])
                    for index in range(min(len(headers), len(values)))
                    if headers[index]
                })
            return rows
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError('Excel 文件无法解析: %s' % exc)

    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('CSV 文件必须是 UTF-8 编码')
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError('CSV 缺少表头')
    return list(reader)


def _parse_int(value, field, minimum=None, maximum=None, default=0):
    try:
        result = int(value if value not in (None, '') else default)
    except (TypeError, ValueError):
        raise ValueError('%s 必须是整数' % field)
    if minimum is not None and result < minimum:
        raise ValueError('%s 不能小于 %s' % (field, minimum))
    if maximum is not None and result > maximum:
        raise ValueError('%s 不能大于 %s' % (field, maximum))
    return result


def _parse_decimal(value, field, minimum=0, maximum=100, default='100'):
    value = str(value if value not in (None, '') else default)
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ValueError('%s 必须是数字' % field)
    if result < minimum or result > maximum:
        raise ValueError('%s 必须在 %s 到 %s 之间' % (field, minimum, maximum))
    return result


def _upsert_rows(resource, config, rows, mode, dry_run=False):
    from .models import Department, JobLevel, MemberLevel, Position, PositionAssignment, Region

    model = config['model']
    codes = [str(row.get('code') or '').strip() for row in rows]
    if any(not code for code in codes):
        raise ValueError('每行都必须填写 code')
    if len(codes) != len(set(codes)):
        raise ValueError('CSV 中存在重复 code')

    created = []
    updated = []
    skipped = []
    errors = []
    parent_rows = []
    with transaction.atomic():
        for index, row in enumerate(rows, start=2):
            code = str(row.get('code') or '').strip()
            name = str(row.get('name') or '').strip()
            if not name:
                errors.append({'row': index, 'message': 'name 不能为空'})
                continue
            existing = model.objects.filter(code=code).first()
            if existing and mode == 'insert':
                skipped.append(code)
                continue
            try:
                if resource == 'departments':
                    obj = existing or Department(code=code)
                    obj.name = name[:150]
                    obj.type = _parse_int(row.get('type'), 'type', 1, 4, 3)
                    obj.leader = str(row.get('leader') or '')[:50]
                    obj.phone = str(row.get('phone') or '')[:30]
                    obj.email = str(row.get('email') or '')[:254]
                    obj.sort = _parse_int(row.get('sort'), 'sort', 0, 999999, 0)
                    obj.status = _import_bool(row.get('status'), True)
                    obj.note = str(row.get('note') or '')[:255]
                    parent_rows.append((obj, str(row.get('parent_code') or '').strip()))
                elif resource == 'positions':
                    obj = existing or Position(code=code)
                    obj.name = name[:150]
                    job_level_code = str(row.get('job_level_id') or '').strip()
                    obj.job_level = JobLevel.objects.filter(code=job_level_code).first() if job_level_code else None
                    obj.sort = _parse_int(row.get('sort'), 'sort', 0, 999999, 0)
                    obj.status = _import_bool(row.get('status'), True)
                    obj.note = str(row.get('note') or '')[:255]
                elif resource == 'job_levels':
                    obj = existing or JobLevel(code=code)
                    obj.name = name[:150]
                    obj.level_order = _parse_int(row.get('level_order'), 'level_order', 0, 9999, 0)
                    obj.description = str(row.get('description') or '')[:255]
                    obj.sort = _parse_int(row.get('sort'), 'sort', 0, 999999, 0)
                    obj.status = _import_bool(row.get('status'), True)
                elif resource == 'regions':
                    obj = existing or Region(code=code)
                    obj.name = name[:150]
                    obj.level = _parse_int(row.get('level'), 'level', 1, 5, 1)
                    obj.sort = _parse_int(row.get('sort'), 'sort', 0, 999999, 0)
                    obj.status = _import_bool(row.get('status'), True)
                    obj.note = str(row.get('note') or '')[:255]
                    parent_rows.append((obj, str(row.get('parent_code') or '').strip()))
                else:
                    obj = existing or MemberLevel(code=code)
                    obj.name = name[:150]
                    obj.min_points = _parse_int(row.get('min_points'), 'min_points', 0, 999999999, 0)
                    obj.discount = _parse_decimal(row.get('discount'), 'discount')
                    obj.icon = str(row.get('icon') or '')[:50]
                    obj.sort = _parse_int(row.get('sort'), 'sort', 0, 999999, 0)
                    obj.status = _import_bool(row.get('status'), True)
                    obj.description = str(row.get('description') or '')[:255]
                if not dry_run:
                    obj.save()
                (updated if existing else created).append(code)
            except (ValueError, IntegrityError) as exc:
                errors.append({'row': index, 'message': str(exc)})

        if parent_rows and not dry_run:
            by_code = {}
            for obj, parent_code in parent_rows:
                by_code[obj.code] = obj
                if parent_code:
                    parent = Department.objects.filter(code=parent_code).first() \
                        if resource == 'departments' else Region.objects.filter(code=parent_code).first()
                    if not parent:
                        errors.append({
                            'row': 'parent:' + obj.code,
                            'message': '上级编码不存在: %s' % parent_code,
                        })
                        continue
                    obj.parent = parent
                    obj.save(update_fields=['parent'])
                else:
                    obj.parent = None
                    obj.save(update_fields=['parent'])
    return {
        'created': len(created),
        'updated': len(updated),
        'skipped': len(skipped),
        'errors': errors[:50],
        'created_codes': created[:20],
        'updated_codes': updated[:20],
    }


@csrf_exempt
@api_login_required
def data_import(request):
    """POST /api/rbac/data-import/ - 为数据资源导入 CSV 或 XLSX 文件。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    try:
        resource = str(request.POST.get('resource') or '')
        config = _resource_config(resource)
    except ValueError as exc:
        return error_response(str(exc), 400)
    mode = str(request.POST.get('mode') or 'upsert').lower()
    if mode not in ('insert', 'upsert'):
        return error_response(_('导入模式无效'), 400)
    required = [config['add_permission']]
    required_actions = ['add']
    if mode == 'upsert':
        required.append(config['edit_permission'])
        required_actions.append('edit')
    if any(not has_permission(request.user, code, request) for code in required):
        return error_response(_('无权限'), 403)
    for action in required_actions:
        denied = _guard_action(request, config['model'], action)
        if denied:
            return denied
    uploaded = request.FILES.get('file')
    if not uploaded:
        return error_response(_('请选择 CSV 或 Excel 文件'), 400)
    try:
        rows = _uploaded_rows(uploaded)
        max_rows = get_int_setting('LAYUIX_DATA_IMPORT_MAX_ROWS', 10000)
        if len(rows) > max_rows:
            raise ValueError('单次最多导入 %s 行' % max_rows)
        result = _upsert_rows(resource, config, rows, mode)
    except ValueError as exc:
        return error_response(str(exc), 400)
    return success_response(result, msg=_('导入完成'))


@csrf_exempt
@api_login_required
def data_batch_delete(request):
    """POST /api/rbac/data-batch-delete/ - 批量删除选中的数据行。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    try:
        resource = str(body.get('resource') or '')
        config = _resource_config(resource)
    except ValueError as exc:
        return error_response(str(exc), 400)
    if not has_permission(request.user, config['delete_permission'], request):
        return error_response(_('无权限'), 403)
    raw_ids = body.get('ids')
    if not isinstance(raw_ids, list) or not raw_ids:
        return error_response(_('请选择要删除的数据'), 400)
    try:
        ids = {int(item) for item in raw_ids}
    except (TypeError, ValueError):
        return error_response(_('ID 必须是整数'), 400)
    max_ids = get_int_setting('LAYUIX_DATA_BATCH_MAX_IDS', 500)
    if len(ids) > max_ids:
        return error_response(_('单次最多操作 %s 条') % max_ids, 400)

    from .abac import allowed_runtime_pks

    model = config['model']
    ids, decision = allowed_runtime_pks(
        model.objects.filter(pk__in=ids), request, model, 'delete'
    )
    if not decision.allowed:
        return error_response(_('无权限'), 403)
    objects = list(model.objects.filter(pk__in=ids)) if ids else []
    skipped = []
    deletable = []
    for obj in objects:
        children = getattr(obj, 'children', None)
        if children is not None and children.exclude(pk__in=ids).exists():
            skipped.append({'id': obj.pk, 'name': str(obj)})
        else:
            deletable.append(obj)
    deleted = []
    with transaction.atomic():
        for obj in deletable:
            deleted.append(obj.pk)
            obj.delete()
    return success_response({
        'deleted': len(deleted),
        'deleted_ids': deleted,
        'skipped': skipped,
    }, msg='批量删除完成')


@csrf_exempt
@api_login_required
def data_batch_status(request):
    """POST /api/rbac/data-batch-status/ - 批量启用或停用选中行。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    try:
        resource = str(body.get('resource') or '')
        config = _resource_config(resource)
    except ValueError as exc:
        return error_response(str(exc), 400)
    if not has_permission(request.user, config['edit_permission'], request):
        return error_response(_('无权限'), 403)
    raw_ids = body.get('ids')
    if not isinstance(raw_ids, list) or not raw_ids:
        return error_response(_('请选择数据'), 400)
    try:
        ids = {int(item) for item in raw_ids}
    except (TypeError, ValueError):
        return error_response(_('ID 必须是整数'), 400)
    max_ids = get_int_setting('LAYUIX_DATA_BATCH_MAX_IDS', 500)
    if len(ids) > max_ids:
        return error_response(_('单次最多操作 %s 条') % max_ids, 400)
    from .abac import allowed_runtime_pks

    target = _as_bool(body.get('status'), True)
    ids, decision = allowed_runtime_pks(
        config['model'].objects.filter(pk__in=ids), request, config['model'], 'edit'
    )
    if not decision.allowed:
        return error_response(_('无权限'), 403)
    updated = config['model'].objects.filter(pk__in=ids).update(status=target) if ids else 0
    return success_response({'updated': updated, 'status': target}, msg=_('状态已更新'))
