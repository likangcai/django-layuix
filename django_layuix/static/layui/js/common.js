/**
 * 公共JS工具 - django-layuix
 */

// ==================== Token管理 ====================

// 获取存储的token
function getToken() {
    try {
        return sessionStorage.getItem('admin_token') || localStorage.getItem('admin_token') || '';
    } catch(e) {
        return '';
    }
}

// 保存token
function setToken(token) {
    try {
        sessionStorage.setItem('admin_token', token);
        localStorage.setItem('admin_token', token);
    } catch(e) {}
}

// 清除token
function clearToken() {
    try {
        sessionStorage.removeItem('admin_token');
        localStorage.removeItem('admin_token');
    } catch(e) {}
}

// 获取用户信息的 fetch 配置：独立页面可能没有 session，只有 Bearer token。
function userinfoFetchOptions() {
    var options = {credentials: 'same-origin', headers: {}};
    var token = getToken();
    if (token) options.headers.Authorization = 'Bearer ' + token;
    return options;
}

// 获取存储的 refresh token
function getRefreshToken() {
    try {
        return sessionStorage.getItem('admin_refresh_token') || localStorage.getItem('admin_refresh_token') || '';
    } catch(e) {
        return '';
    }
}

// 保存 refresh token
function setRefreshToken(refreshToken) {
    try {
        sessionStorage.setItem('admin_refresh_token', refreshToken);
        localStorage.setItem('admin_refresh_token', refreshToken);
    } catch(e) {}
}

// 清除 refresh token
function clearRefreshToken() {
    try {
        sessionStorage.removeItem('admin_refresh_token');
        localStorage.removeItem('admin_refresh_token');
    } catch(e) {}
}

// 退出时同时清除本地令牌对，避免下次请求继续携带旧凭据
function clearLocalTokens() {
    clearToken();
    clearRefreshToken();
}

// ==================== API请求封装 ====================

function handleLoginExpired(payload, callback) {
    clearLocalTokens();
    if (window.LayuiUI && typeof window.LayuiUI.realtime === 'object') {
        window.LayuiUI.realtime.disconnect();
    }
    if (window.layer) {
        window.layer.msg((typeof t === 'function' ? t('login.expired') : '登录已过期，请重新登录'), {icon: 2});
    }
    // 同步清除 Django Session，避免登录页因会话仍有效而跳回后台。
    var logout = fetch('/admin/api/rbac/logout/', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: '{}'
    });
    var goLogin = function() {
        var loginUrl = window.ADMIN_LOGIN_URL || '/admin/login/';
        if (window.top) {
            window.top.location.href = loginUrl;
        } else {
            window.location.href = loginUrl;
        }
    };
    logout.then(goLogin, goLogin);
    if (callback) callback(payload || {code: 401, msg: '未登录'});
}

// 获取layui模块的引用（延迟获取，因为子页面可能在iframe中）
function _getLayui() {
    try {
        if (typeof layui !== 'undefined') {
            return layui;
        }
        if (window.parent && window.parent.layui) {
            return window.parent.layui;
        }
    } catch(e) {}
    return null;
}

// 统一 AJAX 超时：页面初始化模板等请求不应永久挂起。
var AJAX_TIMEOUT_MS = 30000;
function applyAjaxTimeout($) {
    if ($ && typeof $.ajaxSetup === 'function') {
        $.ajaxSetup({timeout: AJAX_TIMEOUT_MS});
    }
}
(function initAjaxTimeout() {
    applyAjaxTimeout(window.jQuery || window.$);
    var layuiApi = _getLayui();
    if (layuiApi) applyAjaxTimeout(layuiApi.$);
})();

// 统一弹窗关闭行为：确保 X、底部取消按钮以及只有单个取消按钮的场景都能关闭。
// layui 模块可能在 common.js 之后异步加载，因此这里做有限次探测。
function patchLayerCloseDefaults() {
    var api = _getLayui();
    if (!api || !api.layer || api.layer.__layuiCloseDefaultsPatched) return false;

    var layer = api.layer;
    var originalOpen = layer.open;
    layer.open = function(options) {
        options = options || {};
        if (options.closeBtn === undefined) options.closeBtn = 1;

        if (Array.isArray(options.btn) && typeof options.yes !== 'function') {
            options.yes = function(index) { layer.close(index); };
        }
        if (Array.isArray(options.btn) && options.btn.length > 1 && typeof options.btn2 !== 'function') {
            options.btn2 = function(index) { layer.close(index); };
        }

        var originalCancel = options.cancel;
        options.cancel = function(index) {
            if (typeof originalCancel === 'function' && originalCancel(index) === false) {
                return false;
            }
            layer.close(index);
        };

        return originalOpen.call(layer, options);
    };
    layer.__layuiCloseDefaultsPatched = true;
    return true;
}

// Layui 2.13.9 新增 form.filterDisabled。默认保持本项目既有行为（disabled 字段参与取值），
// 可通过 LAYUI_CONFIG.form_filter_disabled = true 显式排除 disabled 字段。
function applyLayuiCompatibility() {
    var api = _getLayui();
    if (!api || !api.form || typeof api.form.set !== 'function' || api.form.__layuiCompatPatched) return false;
    var raw = (window.LAYUI_CONFIG || {}).form_filter_disabled;
    var filterDisabled = raw === true || raw === 1 || String(raw).toLowerCase() === 'true';
    api.form.set({filterDisabled: filterDisabled});
    api.form.__layuiCompatPatched = true;
    return true;
}

if (typeof window !== 'undefined') {
    patchLayerCloseDefaults();
    applyLayuiCompatibility();
    var layuiPatchAttempts = 0;
    var layuiPatchTimer = setInterval(function() {
        layuiPatchAttempts++;
        var layerPatched = patchLayerCloseDefaults();
        var formPatched = applyLayuiCompatibility();
        if ((layerPatched && formPatched) || layuiPatchAttempts > 50) clearInterval(layuiPatchTimer);
    }, 100);
}

// layui 的 form 模块没有 off()，这里用标志位保证同一个事件处理器只注册一次。
function bindFormOnce(filter, callback) {
    var api = _getLayui();
    if (!api || !api.form || typeof api.form.on !== 'function') return;
    var key = '__layuiFormBound_' + filter.replace(/[^a-zA-Z0-9]/g, '_');
    if (window[key]) return;
    window[key] = true;
    api.form.on(filter, callback);
}

/**
 * 使用当前同源会话换取新 Token，用于旧会话无本地 Token 或 Token 过期后的自动恢复。
 * @returns {Promise<boolean>}
 */
var tokenIssuePromise = null;
function issueApiToken() {
    if (tokenIssuePromise) return tokenIssuePromise;
    tokenIssuePromise = fetch('/admin/api/rbac/token/issue/', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: '{}'
    }).then(function(response) {
        if (!response.ok) return null;
        return response.json();
    }).then(function(res) {
        if (res && res.code === 200 && res.data && res.data.token) {
            setToken(res.data.token);
            return true;
        }
        return false;
    }).catch(function() {
        return false;
    }).then(function(result) {
        tokenIssuePromise = null;
        return result;
    });
    return tokenIssuePromise;
}

/**
 * 使用 refresh token 换取新的令牌对；并发 401 共用同一次刷新，避免重复轮换导致 refresh token 失效。
 * @returns {Promise<boolean>}
 */
var refreshTokenPromise = null;
function refreshApiToken() {
    var refreshToken = getRefreshToken();
    if (!refreshToken) return Promise.resolve(false);
    if (refreshTokenPromise) return refreshTokenPromise;
    refreshTokenPromise = fetch('/admin/api/rbac/token/refresh/', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({refresh_token: refreshToken})
    }).then(function(response) {
        if (!response.ok) return null;
        return response.json();
    }).then(function(res) {
        var data = res && res.code === 200 ? res.data : null;
        var accessToken = data && (data.access_token || data.token);
        if (!accessToken) return false;
        setToken(accessToken);
        // 后端轮换 refresh token；未返回新值时保留原值，避免误清除可用凭据。
        if (data.refresh_token) setRefreshToken(data.refresh_token);
        return true;
    }).catch(function() {
        return false;
    }).then(function(result) {
        refreshTokenPromise = null;
        return result;
    });
    return refreshTokenPromise;
}

function handleApiUnauthorized(options, url, payload, callback) {
    var _layui = _getLayui();
    var $ = _layui ? _layui.$ : (window.jQuery || window.$);
    var path = String(url || '');
    // 刷新/退出/换取令牌接口自身不再尝试刷新，避免死循环。
    var excluded = path.indexOf('/rbac/token/refresh/') > -1
        || path.indexOf('/rbac/logout/') > -1
        || path.indexOf('/rbac/token/issue/') > -1;
    if (excluded || options.__tokenRetried) {
        handleLoginExpired(payload, callback);
        return;
    }
    // 有 refresh token：先换新令牌对，再重试原请求（只重试一次）。
    if (getRefreshToken()) {
        refreshApiToken().then(function(ok) {
            if (ok) {
                options.__tokenRetried = true;
                $.ajax(options);
                return;
            }
            handleLoginExpired(payload, callback);
        });
        return;
    }
    // 没有 refresh token：保留旧版本升级后本地无 Token、但会话仍有效的恢复场景。
    if (options.__hadToken) {
        handleLoginExpired(payload, callback);
        return;
    }
    issueApiToken().then(function(ok) {
        if (ok) {
            options.__tokenRetried = true;
            $.ajax(options);
            return;
        }
        handleLoginExpired(payload, callback);
    });
}

/**
 * API请求封装
 * @param {string} method - HTTP方法
 * @param {string} url - 请求URL
 * @param {object|null} data - 请求数据
 * @param {function} callback - 回调函数
 * @param {number} [timeoutMs] - 可选超时（毫秒），默认 30000
 * @returns {Promise} 返回Promise对象
 */
function api(method, url, data, callback, timeoutMs) {
    var _layui = _getLayui();
    var $ = _layui ? _layui.$ : (window.jQuery || window.$);
    var layer = _layui ? _layui.layer : null;

    applyAjaxTimeout($);
    var requestTimeout = Number(timeoutMs) > 0 ? Number(timeoutMs) : AJAX_TIMEOUT_MS;
    var options = {
        method: method,
        url: url,
        dataType: 'json',
        contentType: 'application/json',
        timeout: requestTimeout,
        data: data ? JSON.stringify(data) : null,
        beforeSend: function(xhr) {
            // Token认证（优先级更高）
            var token = getToken();
            options.__hadToken = !!token;
            if (token) {
                xhr.setRequestHeader('Authorization', 'Bearer ' + token);
            } else {
                // CSRF token认证（备选）
                var csrfToken = null;
                var match = document.cookie.match(/csrftoken=([^;]+)/);
                if (match) {
                    csrfToken = match[1];
                } else {
                    var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
                    if (input) csrfToken = input.value;
                }
                if (csrfToken) {
                    xhr.setRequestHeader('X-CSRFToken', csrfToken);
                }
            }
        },
        success: function(res) {
            // need_config 是业务提示（AI 未配置），不能触发统一登录过期流程。
            if (res.code === 401 && res.data && res.data.need_config) {
                if (callback) callback(res);
                return;
            }
            if (res.code === 401) {
                handleApiUnauthorized(options, url, res, callback);
                return;
            }
            if (res.code === 403) {
                if (layer) layer.msg((typeof t === 'function' ? t('common.noPermission') : '无权限执行此操作'), {icon: 2});
                if (callback) callback(res);
                return;
            }
            if (callback) callback(res);
        },
        error: function(xhr) {
            // 401 由后端直接返回 HTTP 状态码，必须走统一登录过期流程
            if (xhr && xhr.status === 401) {
                var expiredRes = {code: 401, msg: '未登录'};
                try { expiredRes = JSON.parse(xhr.responseText) || expiredRes; } catch (e) {}
                if (expiredRes.data && expiredRes.data.need_config) {
                    if (callback) callback(expiredRes);
                    return;
                }
                handleApiUnauthorized(options, url, expiredRes, callback);
                return;
            }
            // 尝试解析后端返回的JSON错误信息
            var errMsg = (typeof t === 'function' ? t('common.networkError') : '网络请求失败');
            try {
                var res = JSON.parse(xhr.responseText);
                if (res && res.msg) {
                    errMsg = res.msg;
                }
            } catch(e) {}
            if (layer) {
                layer.msg(errMsg, {icon: 2});
            }
            // 将错误响应也传给callback，让调用方可以处理
            if (callback) {
                try {
                    var res = JSON.parse(xhr.responseText);
                    callback(res);
                } catch(e) {
                    callback({code: xhr.status || 500, msg: errMsg});
                }
            }
        }
    };
    if (data) {
        options.data = JSON.stringify(data);
        options.contentType = 'application/json';
    }
    return $.ajax(options);
}

function getApi(url, callback) { return api('GET', url, null, callback); }
function postApi(url, data, callback, timeoutMs) { return api('POST', url, data, callback, timeoutMs); }
function putApi(url, data, callback) { return api('PUT', url, data, callback); }
function deleteApi(url, callback) { return api('DELETE', url, null, callback); }

// 获取URL参数
function getQueryParam(name) {
    var reg = new RegExp('(^|&)' + name + '=([^&]*)(&|$)');
    var r = window.location.search.substr(1).match(reg);
    return r ? decodeURIComponent(r[2]) : null;
}

// 获取父页面用户信息
function getParentUser() {
    try {
        if (window.parent && window.parent.currentUser) {
            return window.parent.currentUser;
        }
    } catch(e) {}
    return null;
}

// 在父页面打开Tab：统一工作台的子操作可能位于多层 iframe 中，
// 优先使用顶层后台框架的 openTab，再回退到直接父页面。
function openParentTab(title, url) {
    try {
        if (window.top && window.top !== window && typeof window.top.openTab === 'function') {
            window.top.openTab(title, url);
            return;
        }
    } catch(e) {}
    try {
        if (window.parent && window.parent !== window && typeof window.parent.openTab === 'function') {
            window.parent.openTab(title, url);
        }
    } catch(e) {}
}

// 任意颜色主题：写入 CSS 变量并广播给所有 iframe
function applyCustomThemeVars(variables) {
    var data = variables || {};
    window.currentCustomTheme = data;
    var styleId = 'layuix-custom-theme-style';
    var style = document.getElementById(styleId);
    if (!style) {
        style = document.createElement('style');
        style.id = styleId;
        document.head.appendChild(style);
    }
    var lines = [];
    Object.keys(data).forEach(function(key) {
        if (/^--[a-zA-Z0-9-]+$/.test(key) && data[key]) {
            lines.push(key + ':' + data[key] + ';');
        }
    });
    style.textContent = ':root{' + lines.join('') + '}';
    if (window.parent === window) {
        var mode = document.documentElement.getAttribute('data-theme-mode') || 'light';
        var iframes = document.querySelectorAll('iframe[id^="iframe_"]');
        Array.prototype.forEach.call(iframes, function(iframe) {
            try {
                iframe.contentWindow.postMessage({
                    type: 'themeChange', themeMode: mode, theme: mode,
                    customTheme: data
                }, '*');
            } catch(e) {}
        });
    }
}
window.applyCustomThemeVars = applyCustomThemeVars;

// 子页面继承父页面主题：唯一协议是 data-theme-mode + themeChange{themeMode,theme,customTheme}
function inheritTheme() {
    var root = document.documentElement;
    try {
        var parentRoot = null;
        try {
            parentRoot = window.parent && window.parent.document && window.parent.document.documentElement;
        } catch(e) {}
        var themeMode = parentRoot ? parentRoot.getAttribute('data-theme-mode') : null;
        var legacyTheme = parentRoot ? parentRoot.getAttribute('data-theme') : null;
        if (!themeMode) {
            themeMode = localStorage.getItem('theme') || 'light';
        }
        if (['light', 'dark', 'high-contrast'].indexOf(themeMode) < 0) {
            themeMode = 'light';
        }
        root.setAttribute('data-theme-mode', themeMode);
        root.setAttribute('data-theme', legacyTheme || themeMode);
    } catch(e) {
        root.setAttribute('data-theme-mode', 'dark');
        root.setAttribute('data-theme', 'dark');
    }
    if (!window.__layuiThemeListenerBound) {
        window.__layuiThemeListenerBound = true;
        window.addEventListener('message', function(e) {
            if (!e.data || e.data.type !== 'themeChange') return;
            var mode = e.data.themeMode || e.data.theme;
            if (['light', 'dark', 'high-contrast'].indexOf(mode) < 0) mode = 'light';
            document.documentElement.setAttribute('data-theme-mode', mode);
            document.documentElement.setAttribute('data-theme', e.data.theme || mode);
            if (e.data.customTheme && typeof window.applyCustomThemeVars === 'function') {
                window.applyCustomThemeVars(e.data.customTheme);
            }
        });
    }
}
// 兼容历史页面中直接调用 syncParentTheme() 的写法
window.syncParentTheme = inheritTheme;

// 接收父窗口的语言切换广播，保持 iframe 内文案同步
if (!window.__layuiLangListenerBound) {
    window.__layuiLangListenerBound = true;
    window.addEventListener('message', function(e) {
        if (!e.data || e.data.type !== 'languageChange') return;
        var lang = e.data.lang;
        if (lang !== 'zh-hans' && lang !== 'en') return;
        try {
            if (window.I18N && typeof window.I18N.setLang === 'function') {
                window.I18N.setLang(lang);
            } else if (typeof I18N !== 'undefined' && I18N.setLang) {
                I18N.setLang(lang);
            }
            if (typeof renderI18n === 'function') renderI18n();
            document.querySelectorAll('[data-i18n]').forEach(function(el) {
                var key = el.getAttribute('data-i18n');
                if (key && typeof t === 'function') {
                    var value = t(key);
                    if (value && value !== key) el.textContent = value;
                }
            });
        } catch(err) {}
    });
}

// 防抖
function debounce(fn, delay) {
    var timer = null;
    return function() {
        var context = this, args = arguments;
        clearTimeout(timer);
        timer = setTimeout(function() { fn.apply(context, args); }, delay);
    };
}

// 确认删除
function confirmDelete(msg, callback) {
    var _layui = _getLayui();
    if (_layui && _layui.layer) {
        var message = msg || (typeof t === 'function' ? t('common.confirmDelete') : '确定要删除吗？');
        var title = (typeof t === 'function' ? t('common.deleteConfirmTitle') : '删除确认');
        var btn1 = (typeof t === 'function' ? t('common.confirm') : '确定');
        var btn2 = (typeof t === 'function' ? t('common.cancel') : '取消');
        _layui.layer.confirm(message, {
            icon: 3,
            title: title,
            skin: 'layui-layer-admin',
            btn: [btn1, btn2]
        }, function(index) {
            _layui.layer.close(index);
            if (callback) callback();
        });
    }
}

// 获取问候语
function getGreeting() {
    var lang = (window.I18N && window.I18N.currentLang) || 'zh-hans';
    var h = new Date().getHours();
    if (lang === 'en') {
        if (h < 6) return 'Good Night';
        if (h < 12) return 'Good Morning';
        if (h < 18) return 'Good Afternoon';
        return 'Good Evening';
    }
    if (h < 6) return '凌晨好';
    if (h < 9) return '早上好';
    if (h < 12) return '上午好';
    if (h < 14) return '中午好';
    if (h < 17) return '下午好';
    if (h < 19) return '傍晚好';
    return '晚上好';
}

// 获取当前时间字符串
function getCurrentTime() {
    var now = new Date();
    var y = now.getFullYear();
    var m = String(now.getMonth() + 1).padStart(2, '0');
    var d = String(now.getDate()).padStart(2, '0');
    var h = String(now.getHours()).padStart(2, '0');
    var min = String(now.getMinutes()).padStart(2, '0');
    var s = String(now.getSeconds()).padStart(2, '0');
    return y + '-' + m + '-' + d + ' ' + h + ':' + min + ':' + s;
}

// HTML转义
function escapeHtml(str) {
    if (str === 0 || str === false) str = String(str);
    if (!str) return '';
    var div = document.createElement('div');
    div.appendChild(document.createTextNode(str));
    return div.innerHTML
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

/**
 * 渲染layui模板 - 将 {{ t('key') }} 替换为翻译后的文本
 * 解决 layui <script type="text/html"> 模板通过 .html() 获取时 {{ t() }} 不生效的问题
 * @param {string} tplId - 模板script标签的id
 * @param {object} [data] - 额外的模板数据
 * @returns {string} 渲染后的HTML字符串
 */
function renderTpl(tplId, data) {
    var _layui = _getLayui();
    if (!_layui || !_layui.laytpl) {
        // fallback: 直接返回原始HTML并用正则替换 {{ t('key') }}
        var srcEl = document.getElementById(tplId);
        if (!srcEl) return '';
        var html = srcEl.innerHTML;
        html = html.replace(/\{\{\s*t\(['"]([^'"]+)['"]\)\s*\}\}/g, function(match, key) {
            return (typeof t === 'function') ? t(key) : key;
        });
        return html;
    }
    var srcEl = document.getElementById(tplId);
    if (!srcEl) return '';
    var tplHtml = srcEl.innerHTML;
    var render = _layui.laytpl(tplHtml);
    var tplData = Object.assign({t: (typeof t === 'function' ? t : function(k){return k;})}, data || {});
    return render.render(tplData);
}

// ==================== 通用列表 / 弹窗组件 ====================

/**
 * 全站列表页高度基准。以菜单管理页面的观感为基准，统一扣除顶部标题、查询区和分页区。
 * 页面必须通过 LayuiUI.listHeight() 获取，不得再各自写 full-220/full-270 等魔法值。
 */
var STANDARD_LIST_HEIGHT = 'full-170';

function getStandardListHeight() {
    return STANDARD_LIST_HEIGHT;
}

/** 双栏页面的表格高度：按实际宿主容器计算，避免 full-* 魔法值。 */
function getContainerTableHeight(selector) {
    var jq = window.jQuery || (window.layui && window.layui.jquery);
    var host = jq && selector ? jq(selector).first() : null;
    var height = host && host.length ? host.height() : 0;
    return Math.max(220, Math.floor(height || 320) - 2);
}

/** 统一权限判断：超级管理员拥有全部按钮权限。 */
function hasPagePermission(code) {
    var cu = (window.parent && window.parent.currentUser) || window.currentUser || {};
    return !!cu.is_superuser || ((cu.permissions || []).indexOf(code) > -1);
}

/** 弹窗内的 Layui 下拉框直接把选择框作为过滤输入框，下拉列表只保留选项。 */
function enableDialogSelectSearch(box, dl) {
    if (!box || !dl) return;
    var input = box.querySelector('.layui-select-title input');
    if (!input) return;
    var select = box.querySelector('select');
    var remoteUrl = select && select.getAttribute('data-remote-search-url');
    var remoteTimer = null;
    var remoteSeq = 0;
    var oldSearch = dl.querySelector('.layui-select-search');
    if (oldSearch) oldSearch.parentNode.removeChild(oldSearch);
    var empty = dl.querySelector('.layui-select-empty');
    if (!empty) {
        empty = document.createElement('div');
        empty.className = 'layui-select-empty';
        dl.appendChild(empty);
    }
    dl.style.overflowY = 'auto';
    dl.style.overflowX = 'hidden';
    dl.style.overscrollBehavior = 'contain';

    var options = [];
    var refreshOptions = function() {
        options = Array.prototype.slice.call(dl.querySelectorAll('dd'));
        options.forEach(function(option) {
            option.__layuiSearchText = (option.textContent || '').trim().toLowerCase();
            option.style.display = '';
        });
    };
    var apply = function() {
        var keyword = box.__layuiFilterActive ? input.value.trim().toLowerCase() : '';
        var visible = 0;
        options.forEach(function(option) {
            var matched = !keyword || (option.__layuiSearchText || '').indexOf(keyword) > -1;
            option.style.display = matched ? '' : 'none';
            if (matched) visible += 1;
        });
        empty.textContent = visible ? '' : '暂无数据';
        empty.style.display = visible ? 'none' : 'block';
        fitDialogDropdown(box);
    };

    var renderRemoteOptions = function(rows) {
        var selectedValue = String(select.value || '');
        var selectedLabel = '';
        Array.prototype.some.call(select.options, function(option) {
            if (String(option.value) === selectedValue) {
                selectedLabel = option.textContent;
                return true;
            }
            return false;
        });
        Array.prototype.slice.call(dl.querySelectorAll('dd')).forEach(function(dd) {
            dd.parentNode.removeChild(dd);
        });
        while (select.options.length) select.remove(0);
        var appendOption = function(value, label, selected) {
            var stringValue = String(value);
            var dd = document.createElement('dd');
            dd.setAttribute('lay-value', stringValue);
            if (selected) dd.className = 'layui-this';
            dd.textContent = label;
            dl.insertBefore(dd, empty);
            select.add(new Option(label, stringValue));
        };
        appendOption('', select.getAttribute('data-empty-label') || '', !selectedValue);
        var hasSelected = false;
        rows.forEach(function(row) {
            var value = String(row.id);
            var selected = value === selectedValue;
            if (selected) hasSelected = true;
            appendOption(value, (row.name || '') + ' (' + (row.code || '') + ')', selected);
        });
        if (selectedValue && !hasSelected) {
            appendOption(selectedValue, selectedLabel || selectedValue, true);
        }
        select.value = selectedValue;
        empty.style.display = 'none';
        refreshOptions();
        apply();
        fitDialogDropdown(box);
    };

    var loadRemoteOptions = function(keyword) {
        var current = ++remoteSeq;
        if (typeof getApi !== 'function') return;
        var url = remoteUrl + '&keyword=' + encodeURIComponent(keyword || '');
        var excludeId = select.getAttribute('data-exclude-id') || '';
        var excludePrefix = select.getAttribute('data-exclude-prefix') || '';
        if (excludeId) url += '&exclude_id=' + encodeURIComponent(excludeId);
        if (excludePrefix) url += '&exclude_prefix=' + encodeURIComponent(excludePrefix);
        getApi(url, function(res) {
            if (current !== remoteSeq || !res || res.code !== 200) return;
            var payload = res.data || {};
            renderRemoteOptions(Array.prototype.slice.call(payload.list || []));
        });
    };

    refreshOptions();
    apply();
    if (!input.__layuiFilterBound) {
        input.__layuiFilterBound = true;
        input.removeAttribute('readonly');
        input.setAttribute('autocomplete', 'off');
        input.classList.add('layui-select-filter');
        input.addEventListener('focus', function() {
            box.__layuiFilterActive = false;
            if (remoteUrl) {
                loadRemoteOptions('');
                return;
            }
            refreshOptions();
            apply();
            setTimeout(function() { input.select(); }, 0);
        });
        input.addEventListener('input', function(event) {
            event.stopPropagation();
            box.__layuiFilterActive = true;
            if (remoteUrl) {
                if (remoteTimer) clearTimeout(remoteTimer);
                remoteTimer = setTimeout(function() { loadRemoteOptions(input.value); }, 180);
                return;
            }
            apply();
        });
        input.addEventListener('keydown', function(event) {
            event.stopPropagation();
            if (event.key === 'Escape') {
                box.classList.remove('layui-form-selected');
                box.__layuiFilterActive = false;
                return;
            }
            if (event.key === 'Enter') {
                event.preventDefault();
                var first = options.filter(function(option) {
                    return option.style.display !== 'none';
                })[0];
                if (first) first.click();
            }
        });
        input.addEventListener('blur', function() {
            setTimeout(function() {
                if (!box.__layuiFilterActive) return;
                box.__layuiFilterActive = false;
                var selected = box.querySelector('dl dd.layui-this');
                input.value = selected ? (selected.textContent || '').trim() : '';
                refreshOptions();
                apply();
            }, 120);
        });
        dl.addEventListener('click', function() {
            setTimeout(function() {
                box.__layuiFilterActive = false;
                refreshOptions();
                apply();
            }, 0);
        }, true);
    }
}

/** 弹窗内下拉列表按内容区可用空间自动选择方向，避免被标题或按钮区遮挡。 */
function fitDialogDropdown(box) {
    var layer = box.closest && box.closest('.layui-layer.layui-layer-admin');
    var content = layer && layer.querySelector('.layui-layer-content');
    var dl = box.querySelector('dl');
    if (!content || !dl || window.getComputedStyle(dl).display === 'none') return;
    var cr = content.getBoundingClientRect();
    var br = box.getBoundingClientRect();
    dl.style.top = '';
    dl.style.bottom = '';
    dl.style.maxHeight = 'none';
    var dr = dl.getBoundingClientRect();
    if (!dr.height) return;
    var above = br.top - cr.top - 8;
    var below = cr.bottom - br.bottom - 8;
    var openUp = Math.abs(above - below) <= 24
        ? dr.top < br.top - 1
        : above > below;
    var space = openUp ? above : below;
    var naturalHeight = Math.max(dl.scrollHeight, dr.height);
    var maxHeight = Math.max(96, Math.min(naturalHeight, space, 360));
    if (openUp) {
        dl.style.top = 'auto';
        dl.style.bottom = (br.height + 2) + 'px';
    } else {
        dl.style.top = (br.height + 2) + 'px';
        dl.style.bottom = 'auto';
    }
    dl.style.maxHeight = maxHeight + 'px';
}

if (!window.__layuiDialogDropdownFitBound) {
    window.__layuiDialogDropdownFitBound = true;
    document.addEventListener('click', function(event) {
        var target = event.target && event.target.closest
            ? event.target.closest('.layui-layer.layui-layer-admin .layui-form-select')
            : null;
        if (!target) return;
        setTimeout(function() {
            var dl = target.querySelector('dl');
            if (dl && window.getComputedStyle(dl).display !== 'none') {
                enableDialogSelectSearch(target, dl);
                var titleInput = target.querySelector('.layui-select-title input');
                if (titleInput) titleInput.focus();
            }
            fitDialogDropdown(target);
        }, 0);
    }, true);

    document.addEventListener('mousedown', function(event) {
        var boxes = document.querySelectorAll('.layui-layer.layui-layer-admin .layui-form-select');
        Array.prototype.forEach.call(boxes, function(box) {
            if (!box.__layuiFilterActive || (event.target && box.contains(event.target))) return;
            box.__layuiFilterActive = false;
            var input = box.querySelector('.layui-select-title input');
            var selected = box.querySelector('dl dd.layui-this');
            if (input) input.value = selected ? (selected.textContent || '').trim() : '';
            var dl = box.querySelector('dl');
            if (!dl) return;
            Array.prototype.forEach.call(dl.querySelectorAll('dd'), function(dd) {
                dd.style.display = '';
            });
            var empty = dl.querySelector('.layui-select-empty');
            if (empty) empty.style.display = 'none';
            fitDialogDropdown(box);
        });
    }, true);
}

/** Layui 会把 input 的 title 当作开关文字，因此提示统一放 data-hint，再同步到渲染后的开关。 */
function syncSwitchHints(root) {
    var scope = root || document;
    var inputs = scope.querySelectorAll
        ? scope.querySelectorAll('input[lay-skin="switch"][data-hint]')
        : [];
    Array.prototype.forEach.call(inputs, function(input) {
        var switchEl = input.nextElementSibling;
        if (switchEl && switchEl.classList && switchEl.classList.contains('layui-form-switch')) {
            switchEl.setAttribute('title', input.getAttribute('data-hint'));
        }
    });
}

/**
 * 全站唯一分页配置源。所有分页列表统一通过 LayuiUI.standardPage() 获取配置，
 * 页面只允许传入 curr/count/jump 等运行时参数，不得重复定义 limit/limits/layout。
 */
var STANDARD_TABLE_PAGE = {
    limit: 10,
    limits: [10, 20, 30, 50, 100],
    groups: 5,
    layout: ['count', 'prev', 'page', 'next', 'skip', 'limit']
};

function getStandardTablePage(overrides) {
    if (overrides === false) return false;
    var page = Object.assign({}, STANDARD_TABLE_PAGE, overrides === true ? {} : (overrides || {}));
    if (!page.text && window.I18N && I18N.currentLang === 'en') {
        page.text = {
            total: 'Total {total}',
            pagesize: 'items/page',
            page: 'page',
            goto: 'Go to',
            confirm: 'OK'
        };
    }
    return page;
}

/**
 * 统一表格渲染：默认高度、斑马纹、无内置工具栏、统一分页配置。
 * 特殊页面可传 page:false 或覆盖任意 table 配置。
 */
var STRETCH_FIELD_WEIGHTS = {
    name: 1, display_name: 1, dict_name: 1, title: 1, nickname: 1, resource: 1,
    value: 1, dict_value: 1, code: 1, note: 1, remark: 1, description: 1,
    level_display: 1
};

/**
 * Layui 默认给工具栏右侧保留 120px 给默认工具；defaultToolbar 为空时该空间无用，
 * 会让自定义工具栏最后一个按钮换行。这里按实际 DOM 状态同步标记，供全局样式回收空间。
 */
function syncTableToolbarSpacing(root) {
    var scope = root || document;
    var views = scope.querySelectorAll ? scope.querySelectorAll('.layui-table-view') : [];
    Array.prototype.forEach.call(views, function(view) {
        var temp = view.querySelector('.layui-table-tool-temp');
        if (!temp) return;
        var selfTools = view.querySelector('.layui-table-tool-self');
        var hasDefaultTools = !!(selfTools && selfTools.children.length);
        if (hasDefaultTools) view.classList.remove('layui-table-toolbar-no-default-tools');
        else view.classList.add('layui-table-toolbar-no-default-tools');
    });
}

function stretchStandardTableToContainer(view) {
    if (!view || !view.querySelector) return;
    var main = view.querySelector('.layui-table-main');
    var header = view.querySelector('.layui-table-header table');
    if (!main || !header || !main.clientWidth) return;

    var state = view.__layuiStretch;
    // table.reload 会生成新的 laytable-cell-* 类名；缓存指向旧类名时重新采样，
    // 否则隐藏 Tab 首次渲染无宽度、后续切换后仍不会铺满容器。
    if (state && state.columns && state.columns.length
            && !view.querySelector('.' + state.columns[0].keyClass)) {
        state = null;
        view.__layuiStretch = null;
    }
    if (!state) {
        var columns = [];
        var ths = Array.prototype.slice.call(header.querySelectorAll('thead th'));
        ths.forEach(function(th) {
            var field = th.getAttribute('data-field') || '';
            var cell = th.querySelector('.layui-table-cell');
            if (!field || !cell || /^\d+$/.test(field)) return;
            if (/operation|checkbox|status|sort|type|phone|email/.test(field)) return;
            if (field === 'level') return;
            var weight = STRETCH_FIELD_WEIGHTS[field] || 1;
            var keyClass = Array.prototype.slice.call(cell.classList).find(function(cls) {
                return /^laytable-cell-/.test(cls);
            });
            if (!keyClass) return;
            columns.push({
                weight: weight,
                keyClass: keyClass,
                base: cell.clientWidth,
                extra: 0
            });
        });
        if (!columns.length) return;
        state = view.__layuiStretch = {columns: columns};
    }

    state.columns.forEach(function(col) {
        col.extra = 0;
        Array.prototype.forEach.call(view.querySelectorAll('.' + col.keyClass), function(el) {
            el.style.width = col.base + 'px';
        });
    });
    var delta = main.clientWidth - header.scrollWidth;
    if (delta <= 1) return;

    for (var round = 0; round < 4 && delta > 1; round++) {
        var active = state.columns.filter(function(col) {
            return col.extra < Math.max(160, col.base * 2);
        });
        if (!active.length) break;
        var weightSum = active.reduce(function(sum, col) { return sum + col.weight; }, 0);
        var distributed = 0;
        active.forEach(function(col) {
            var cap = Math.max(160, col.base * 2) - col.extra;
            var share = Math.min(cap, Math.floor(delta * col.weight / weightSum));
            if (share > 0) {
                col.extra += share;
                distributed += share;
            }
        });
        delta -= distributed;
    }

    state.columns.forEach(function(col) {
        Array.prototype.forEach.call(view.querySelectorAll('.' + col.keyClass), function(el) {
            el.style.width = (col.base + col.extra) + 'px';
        });
    });
}

function stretchAllStandardTables() {
    var views = document.querySelectorAll('.layui-table-view');
    syncTableToolbarSpacing(document);
    Array.prototype.forEach.call(views, stretchStandardTableToContainer);
}

if (!window.__layuiStretchBound) {
    window.__layuiStretchBound = true;
    window.addEventListener('resize', function() {
        if (window.__layuiStretchTimer) clearTimeout(window.__layuiStretchTimer);
        window.__layuiStretchTimer = setTimeout(stretchAllStandardTables, 100);
    });
}

function renderStandardTable(options) {
    var api = _getLayui();
    if (!api || !api.table) return null;
    var settings = Object.assign({}, options || {});
    var page = settings.page;
    delete settings.page;
    settings.defaultToolbar = settings.defaultToolbar || [];
    settings.escape = settings.escape !== false;
    settings.height = settings.height || STANDARD_LIST_HEIGHT;
    settings.even = settings.even !== false;
    if (!settings.text && window.I18N && I18N.currentLang === 'en') {
        settings.text = { none: I18N.t ? I18N.t('common.noData') : 'No data' };
    }
    settings.page = getStandardTablePage(page === undefined ? true : page);
    var originalDone = settings.done;
    settings.done = function() {
        if (typeof originalDone === 'function') originalDone.apply(this, arguments);
        syncSwitchHints(document);
        applyDataPermissions(document);
        setTimeout(stretchAllStandardTables, 0);
    };
    return api.table.render(settings);
}

/**
 * 服务端分页表格：统一 page/page_size 参数名与 {list,total} 响应解析。
 * 页面只需提供 url、where 与列定义，不得自行实现分页参数或解析逻辑。
 */
function renderServerTable(options) {
    var settings = Object.assign({}, options || {});
    settings.request = settings.request || {pageName: 'page', limitName: 'page_size'};
    settings.parseData = settings.parseData || function(res) {
        var payload = (res && res.data) || {};
        var code = res && res.code === 0 ? 0 : (res && res.code === 200 ? 0 : ((res && res.code) || 1));
        return {
            code: code,
            msg: (res && res.msg) || '',
            count: payload.total || 0,
            data: payload.list || []
        };
    };
    return renderStandardTable(settings);
}

/**
 * 统一行操作列：最多展示两个常用按钮，其余操作收进“更多”菜单。
 * actions: [{event, label, className, icon}]
 */
function renderRowActions(actions) {
    var list = actions || [];
    var primary = list.slice(0, 2);
    var more = list.slice(2);
    var html = '<div class="ui-row-actions">';

    function actionLink(action, hidden) {
        var cls = action.className || 'layui-btn-primary';
        var label = action.shortLabel || action.label || '';
        var title = action.title || action.label || '';
        // 使用原生 button 以支持 Enter/Space 键盘触发，外观仍由 layui-btn 保持。
        return '<button type="button" class="layui-btn layui-btn-xs ' + cls + '" lay-event="' + escapeHtml(action.event) + '"'
            + ' title="' + escapeHtml(title) + '"'
            + (hidden ? ' tabindex="-1"' : '') + '>' + escapeHtml(label) + '</button>';
    }

    primary.forEach(function(action) { html += actionLink(action, false); });
    if (more.length) {
        html += '<span class="ui-row-more">'
            + '<button type="button" class="layui-btn layui-btn-xs layui-btn-primary ui-more-btn"'
            + ' aria-haspopup="menu" aria-expanded="false" aria-controls="uiRowMoreMenu"'
            + ' data-more="' + escapeHtml(JSON.stringify(more)) + '">'
            + t('common.more') + '</button>'
            + '<span class="ui-more-events">';
        more.forEach(function(action) { html += actionLink(action, true); });
        html += '</span></span>';
    }
    return html + '</div>';
}

function _getRowMoreMenu() {
    var menu = document.getElementById('uiRowMoreMenu');
    if (!menu) {
        menu = document.createElement('div');
        menu.id = 'uiRowMoreMenu';
        menu.className = 'ui-row-more-menu';
        menu.setAttribute('role', 'menu');
        document.body.appendChild(menu);
    }
    return menu;
}

function closeRowMoreMenu(menu, restoreFocus) {
    if (!menu) return;
    var target = menu._target;
    menu.classList.remove('is-open');
    if (target) {
        target.setAttribute('aria-expanded', 'false');
        if (restoreFocus && typeof target.focus === 'function') target.focus();
    }
}

document.addEventListener('click', function(event) {
    var button = event.target.closest && event.target.closest('.ui-more-btn');
    var menu = _getRowMoreMenu();
    if (button) {
        event.preventDefault();
        event.stopPropagation();
        if (menu.classList.contains('is-open') && menu._target !== button) {
            closeRowMoreMenu(menu, false);
        }
        var actions = [];
        try { actions = JSON.parse(button.getAttribute('data-more') || '[]'); } catch (e) {}
        menu.innerHTML = actions.map(function(action) {
            return '<a href="javascript:;" role="menuitem" tabindex="-1" data-event="' + escapeHtml(action.event) + '">'
                + escapeHtml(action.label) + '</a>';
        }).join('');
        menu._target = button;
        button.setAttribute('aria-expanded', 'true');
        var rect = button.getBoundingClientRect();
        menu.style.left = Math.max(8, rect.left) + 'px';
        menu.style.top = (rect.bottom + 4) + 'px';
        menu.classList.add('is-open');
        var firstItem = menu.querySelector('[role="menuitem"]');
        if (firstItem && typeof firstItem.focus === 'function') firstItem.focus();
        return;
    }
    var item = event.target.closest && event.target.closest('#uiRowMoreMenu a');
    if (item) {
        event.preventDefault();
        event.stopPropagation();
        var target = menu._target;
        var actionEvent = item.getAttribute('data-event');
        if (target && actionEvent) {
            var hidden = target.closest('.ui-row-actions')
                && target.closest('.ui-row-actions').querySelector('.ui-more-events [lay-event="' + actionEvent + '"]');
            if (hidden) hidden.click();
        }
        closeRowMoreMenu(menu, false);
        return;
    }
    closeRowMoreMenu(menu, false);
});

document.addEventListener('keydown', function(event) {
    var menu = document.getElementById('uiRowMoreMenu');
    if (!menu || !menu.classList.contains('is-open')) return;
    var isEscape = event.key === 'Escape' || event.keyCode === 27;
    if (isEscape) {
        event.preventDefault();
        event.stopPropagation();
        closeRowMoreMenu(menu, true);
        return;
    }

    var key = event.key || '';
    if (key !== 'ArrowDown' && key !== 'ArrowUp' && key !== 'Home' && key !== 'End') return;
    var items = Array.prototype.slice.call(menu.querySelectorAll('[role="menuitem"]'))
        .filter(function(item) { return !item.disabled; });
    if (!items.length) return;
    var current = items.indexOf(document.activeElement);
    var next = current;
    if (key === 'Home') next = 0;
    else if (key === 'End') next = items.length - 1;
    else if (key === 'ArrowDown') next = current < 0 ? 0 : (current + 1) % items.length;
    else next = current <= 0 ? items.length - 1 : current - 1;
    event.preventDefault();
    event.stopPropagation();
    items[next].focus();
});

/**
 * 统一表单弹窗：模板、表单回填、render、保存/取消按钮与精确关闭。
 */
function openStandardDialog(options) {
    var api = _getLayui();
    if (!api || !api.layer) return null;
    var layer = api.layer;
    var form = api.form;
    var $ = api.$ || window.jQuery;
    var settings = Object.assign({}, options || {});
    var content = settings.content || '';
    if (settings.tplId) {
        content = renderTpl(settings.tplId, settings.tplData);
    }
    var originalSuccess = settings.success;
    var originalCancel = settings.cancel;
    var uiText = function(key, fallback) {
        return typeof t === 'function' ? t(key) : fallback;
    };
    var config = Object.assign({}, settings, {
        type: settings.type || 1,
        title: settings.title || '',
        area: settings.area || ['620px', '520px'],
        maxHeight: settings.maxHeight || '80vh',
        skin: settings.skin || 'layui-layer-admin',
        closeBtn: settings.closeBtn === undefined ? 1 : settings.closeBtn,
        btnAlign: settings.btnAlign || 'r',
        content: content,
        success: function(layero, idx) {
            if (form && settings.filter && settings.data) {
                form.val(settings.filter, settings.data);
            }
            if (form && settings.filter) {
                form.render(null, settings.filter);
            }
            syncSwitchHints(layero[0] || layero);
            if (config.maxHeight) {
                var maxHeight = config.maxHeight;
                var $content = layero.find('.layui-layer-content');
                var layerEl = layero && layero[0] && typeof layero[0].getBoundingClientRect === 'function'
                    ? layero[0]
                    : ($content.closest('.layui-layer')[0] || layero);
                var limit = 0;
                if (typeof maxHeight === 'number') {
                    limit = maxHeight;
                } else {
                    var vhMatch = /^([\d.]+)vh$/i.exec(String(maxHeight));
                    var pxMatch = /^([\d.]+)px$/i.exec(String(maxHeight));
                    if (vhMatch) limit = window.innerHeight * parseFloat(vhMatch[1]) / 100;
                    if (pxMatch) limit = parseFloat(pxMatch[1]);
                }
                // 内容可能在 success 回调里才渲染完成（权限树、图标选择器等）。
                // 每次渲染后重新测量并收口高度，避免弹窗超出视口或底部留白。
                function fitLayer() {
                    var chromeHeight = 0;
                    try {
                        chromeHeight = layerEl.getBoundingClientRect().height
                            - ($content[0] ? $content[0].getBoundingClientRect().height : 0);
                    } catch (e) {}
                    var available = Math.max(160, window.innerHeight - chromeHeight - 20);
                    var contentLimit = Math.max(160, Math.min(limit || available, available));
                    $content.css({maxHeight: contentLimit + 'px', overflow: 'auto', overflowX: 'hidden'});
                    // 内容只轻微超出时直接放开，避免 Layui 下拉列表被滚动容器裁切。
                    var contentEl = $content[0];
                    if (contentEl) {
                        var overflowPx = contentEl.scrollHeight - contentEl.clientHeight;
                        var expandedHeight = contentEl.scrollHeight + 4;
                        if (overflowPx > 0 && overflowPx <= 24 && expandedHeight <= available) {
                            $content.css({
                                maxHeight: expandedHeight + 'px',
                                overflow: 'visible',
                                overflowX: 'visible'
                            });
                        }
                    }
                    var actualHeight = layerEl && typeof layerEl.getBoundingClientRect === 'function'
                        ? layerEl.getBoundingClientRect().height
                        : 0;
                    var top = actualHeight > window.innerHeight - 20
                        ? 10
                        : Math.max(10, (window.innerHeight - actualHeight) / 2);
                    if (layerEl && layerEl.style) layerEl.style.top = top + 'px';
                }
                fitLayer();
                layero.data('layuixFitLayer', fitLayer);
            }
            layero.find('.layui-form-item').filter(function() {
                var $item = $(this);
                return $item.find('[lay-submit]').length
                    && !$item.hasClass('menu-form-actions')
                    && !$item.hasClass('role-form-actions');
            }).addClass('layui-dialog-actions');
            layero.find('[data-dialog-cancel]').off('click.dialogCancel').on('click.dialogCancel', function() {
                layer.close(idx);
            });
            if (typeof renderI18n === 'function') renderI18n();
            applyDataPermissions(layero[0] || layero);
            if (typeof originalSuccess === 'function') originalSuccess(layero, idx);
            var fitLayerFn = layero.data('layuixFitLayer');
            if (typeof fitLayerFn === 'function') fitLayerFn();
        },
        cancel: function(idx) {
            if (typeof originalCancel === 'function' && originalCancel(idx) === false) return false;
            layer.close(idx);
        }
    });

    if (settings.standard) {
        config.btn = settings.btn || [uiText('common.save', 'Save'), uiText('common.cancel', 'Cancel')];
        config.yes = settings.yes || function(idx, layero) {
            if (typeof settings.onSubmit === 'function' && settings.onSubmit(layero, idx) === false) return;
            layer.close(idx);
        };
        config.btn2 = settings.btn2 || function(idx, layero) {
            if (typeof settings.onCancel === 'function' && settings.onCancel(layero, idx) === false) return false;
            layer.close(idx);
        };
    } else if (settings.onSubmit && !config.yes) {
        config.yes = function(idx, layero) {
            if (settings.onSubmit(layero, idx) === false) return;
            layer.close(idx);
        };
    }
    if (settings.onCancel && !config.btn2) {
        config.btn2 = function(idx, layero) {
            if (settings.onCancel(layero, idx) === false) return false;
            layer.close(idx);
        };
    }
    // 只读查看类弹窗只有一个“取消”按钮时，统一关闭；避免页面漏写 yes 回调导致按钮无响应。
    if (!config.yes && Array.isArray(config.btn) && config.btn.length === 1
        && config.btn[0] === uiText('common.cancel', 'Cancel')) {
        config.yes = function(idx) { layer.close(idx); };
    }
    if (config.area && config.area.length) {
        var width = String(config.area[0] || '');
        var match = /^(\d+)px$/i.exec(width);
        if (match) {
            var maxWidth = Math.max(320, window.innerWidth - 24);
            if (parseInt(match[1], 10) > maxWidth) config.area[0] = maxWidth + 'px';
        }
    }
    return layer.open(config);
}

/** 视口变化时重新计算已打开弹窗的内容高度，避免 max-height 停留在打开时的视口值。 */
function fitAllStandardDialogs() {
    var jq = window.jQuery || (window.layui && window.layui.$);
    if (!jq) return;
    var layers = document.querySelectorAll('.layui-layer.layui-layer-admin');
    Array.prototype.forEach.call(layers, function(layerEl) {
        var $layer = jq(layerEl);
        var fit = $layer.data('layuixFitLayer');
        if (typeof fit === 'function') fit();
    });
}

if (!window.__layuiDialogFitBound) {
    window.__layuiDialogFitBound = true;
    window.addEventListener('resize', function() {
        if (window.__layuiDialogFitTimer) clearTimeout(window.__layuiDialogFitTimer);
        window.__layuiDialogFitTimer = setTimeout(fitAllStandardDialogs, 100);
    });
}

/**
 * 虚拟滚动表格：支持本地数据、服务端分页混合加载与列宽持久化。
 * cols 使用与 Layui table 相同的 {field,title,width,templet} 结构。
 */
function renderVirtualTable(options) {
    var api = _getLayui();
    var $ = api ? api.$ : (window.jQuery || window.$);
    if (!$ || !options || !options.elem) return null;

    var settings = Object.assign({
        rowHeight: 38,
        buffer: 8,
        height: 420,
        data: [],
        cols: [],
        pageMode: 'client',
        page: 1,
        pageSize: 100,
        total: 0,
        request: {pageName: 'page', limitName: 'page_size'},
        tableKey: '',
        columnsConfigurable: false
    }, options);
    var allColumns = (settings.cols && settings.cols[0] ? settings.cols[0] : (settings.cols || [])).slice();
    allColumns.forEach(function(col, index) {
        if (!col.field && !col.__layuixKey) col.__layuixKey = '__col_' + index;
    });
    var columns = allColumns.slice();
    var storageKey = settings.tableKey ? 'layuix:virtual-table:' + settings.tableKey + ':columns' : '';
    var columnConfig = {order: [], hidden: [], widths: {}};

    function columnKey(col) {
        return col.field || col.__layuixKey;
    }

    function normalizeWidth(value) {
        if (typeof value === 'number' && value >= 60 && value <= 600) return value;
        var raw = String(value || '').trim();
        if (/^\d{2,4}px$/.test(raw)) raw = raw.slice(0, -2);
        if (/^\d{2,4}$/.test(raw)) {
            var width = parseInt(raw, 10);
            return width >= 60 && width <= 600 ? width : null;
        }
        return null;
    }

    function readColumnConfig() {
        if (!storageKey) return {order: [], hidden: [], widths: {}};
        var raw;
        try {
            raw = JSON.parse(localStorage.getItem(storageKey) || 'null');
        } catch (e) {
            raw = null;
        }
        if (!raw) return {order: [], hidden: [], widths: {}};
        if (raw.order || raw.hidden || raw.widths) {
            return {
                order: Array.isArray(raw.order) ? raw.order.filter(function(item) {
                    return typeof item === 'string';
                }) : [],
                hidden: Array.isArray(raw.hidden) ? raw.hidden.filter(function(item) {
                    return typeof item === 'string';
                }) : [],
                widths: raw.widths && typeof raw.widths === 'object' ? raw.widths : {}
            };
        }
        // Compatible with the 1.4.6 index-width storage format.
        var widths = {};
        Object.keys(raw).forEach(function(index) {
            var col = allColumns[parseInt(index, 10)];
            if (col && normalizeWidth(raw[index])) widths[columnKey(col)] = normalizeWidth(raw[index]);
        });
        return {order: [], hidden: [], widths: widths};
    }
    columnConfig = readColumnConfig();

    function applyColumnConfig() {
        var originalKeys = allColumns.map(columnKey);
        var orderedKeys = (columnConfig.order || []).filter(function(key) {
            return originalKeys.indexOf(key) > -1;
        });
        originalKeys.forEach(function(key) {
            if (orderedKeys.indexOf(key) < 0) orderedKeys.push(key);
        });
        var byKey = {};
        allColumns.forEach(function(col, index) { byKey[columnKey(col)] = col; });
        allColumns = orderedKeys.map(function(key) { return byKey[key]; });

        var hidden = new Set((columnConfig.hidden || []).filter(function(key) {
            return originalKeys.indexOf(key) > -1;
        }));
        columns = allColumns.filter(function(col, index) {
            return !hidden.has(columnKey(col));
        });
        if (!columns.length) {
            hidden.clear();
            columns = allColumns.slice();
        }
        allColumns.forEach(function(col, index) {
            var width = normalizeWidth((columnConfig.widths || {})[columnKey(col)]);
            if (width) col.width = width;
        });
    }
    applyColumnConfig();

    var rows = settings.data || [];
    var total = parseInt(settings.total, 10) || rows.length;
    var currentPage = parseInt(settings.page, 10) || 1;
    var loading = false;
    var loadError = null;
    var loaded = false;
    var exhausted = false;
    var lastFailedRequest = null;
    var requestId = 0;
    var root = $('<div class="layuix-virtual-table"></div>');
    var head = $('<div class="layuix-virtual-head"></div>');
    var body = $('<div class="layuix-virtual-body"></div>');
    var topSpacer = $('<div class="layuix-virtual-spacer"></div>');
    var list = $('<div class="layuix-virtual-rows"></div>');
    var bottomSpacer = $('<div class="layuix-virtual-spacer"></div>');
    var state = $('<div class="layuix-virtual-state"></div>');

    function widthStyle(col) {
        if (!col.width) return 'flex:1;';
        return 'width:' + (typeof col.width === 'number' ? col.width + 'px' : col.width) + ';flex:0 0 auto;';
    }

    function renderHead() {
        head.empty();
        columns.forEach(function(col, index) {
            var cell = $('<div class="layuix-virtual-cell" style="' + widthStyle(col) + '">'
                + escapeHtml(col.title || '') + '</div>');
            if (storageKey) {
                cell.append('<span class="layuix-virtual-resizer" data-key="' + escapeHtml(columnKey(col)) + '"></span>');
            }
            head.append(cell);
        });
        if (storageKey && settings.columnsConfigurable) {
            head.append('<div class="layuix-virtual-cell layuix-virtual-column-action" title="'
                + escapeHtml(typeof t === 'function' ? t('virtual.columnSettings') : 'Columns')
                + '"><button type="button" class="layuix-virtual-column-settings"><i class="layui-icon layui-icon-set"></i></button></div>');
        }
    }

    function persistWidths() {
        if (!storageKey) return;
        var visibleKeys = {};
        columns.forEach(function(col, index) { visibleKeys[columnKey(col)] = true; });
        columnConfig.order = allColumns.map(function(col, index) { return columnKey(col); });
        columnConfig.hidden = allColumns
            .filter(function(col, index) { return !visibleKeys[columnKey(col)]; })
            .map(function(col, index) { return columnKey(col); });
        columnConfig.widths = {};
        allColumns.forEach(function(col, index) {
            if (col.width) columnConfig.widths[columnKey(col)] = col.width;
        });
        try { localStorage.setItem(storageKey, JSON.stringify(columnConfig)); } catch (e) {}
    }

    function showState(type, message) {
        if (!type) {
            state.hide().empty();
            return;
        }
        var icon = type === 'loading' ? 'layui-icon-loading-1 layui-anim layui-anim-rotate layui-anim-loop' : 'layui-icon-close-fill';
        state.removeClass('is-loading is-error').addClass('is-' + type)
            .html('<i class="layui-icon ' + icon + '"></i><span>' + escapeHtml(message || '') + '</span>'
                + (type === 'error' ? '<button type="button" class="layui-btn layui-btn-xs layui-btn-primary">'
                    + escapeHtml(typeof t === 'function' ? t('common.retry') : 'Retry') + '</button>' : ''))
            .show();
        if (type === 'error') {
            state.find('button').on('click', function() { instance.retry(); });
        }
    }

    function safeTemplateHtml(value) {
        if (value === null || value === undefined) return '';
        return value && value.__html ? String(value.__html) : escapeHtml(value);
    }

    function cellHtml(row, col, index) {
        if (typeof col.templet === 'function') {
            return safeTemplateHtml(col.templet(row[col.field], row, index));
        }
        if (typeof col.templet === 'string' && api && api.laytpl) {
            var tpl = col.templet.charAt(0) === '#'
                ? ($(col.templet).html() || '')
                : col.templet;
            if (tpl) return safeTemplateHtml(api.laytpl(tpl).render(row));
        }
        var value = row[col.field];
        return escapeHtml(value === null || value === undefined ? '' : value);
    }

    function renderWindow() {
        var rowHeight = Math.max(1, parseInt(settings.rowHeight, 10) || 38);
        var viewport = body.innerHeight() || rowHeight * 10;
        var scrollTop = body.scrollTop();
        var start = Math.max(0, Math.floor(scrollTop / rowHeight) - (settings.buffer || 0));
        var end = Math.min(
            rows.length,
            Math.ceil((scrollTop + viewport) / rowHeight) + (settings.buffer || 0)
        );
        topSpacer.css('height', (start * rowHeight) + 'px');
        bottomSpacer.css('height', ((rows.length - end) * rowHeight) + 'px');
        var html = [];
        for (var i = start; i < end; i++) {
            var cells = columns.map(function(col) {
                return '<div class="layuix-virtual-cell" style="' + widthStyle(col) + '">'
                    + cellHtml(rows[i], col, i) + '</div>';
            }).join('');
            if (storageKey && settings.columnsConfigurable) {
                cells += '<div class="layuix-virtual-cell layuix-virtual-column-action"></div>';
            }
            html.push('<div class="layuix-virtual-row" style="height:' + rowHeight + 'px">' + cells + '</div>');
        }
        list.html(html.join(''));
        if (settings.pageMode === 'server' && loaded && !loading && !loadError && !exhausted
            && rows.length > 0 && rows.length < total
            && scrollTop + viewport >= rows.length * rowHeight - rowHeight * 2) {
            instance.loadPage(currentPage + 1, true);
        }
    }

    function applyPayload(payload, append) {
        var parsed = typeof settings.parseData === 'function'
            ? settings.parseData(payload) : payload;
        var batch = (parsed && parsed.data) || [];
        if (parsed && (parsed.count !== undefined || parsed.total !== undefined)) {
            total = parseInt(parsed.count !== undefined ? parsed.count : parsed.total, 10) || 0;
        }
        rows = append ? rows.concat(batch) : batch;
        currentPage = append ? currentPage + 1 : (parseInt(settings.page, 10) || 1);
        loaded = true;
        if (!batch.length) exhausted = true;
        showState(null);
        renderWindow();
        if (typeof settings.success === 'function') settings.success(rows, payload);
    }

    var instance = {
        elem: root,
        rows: function() { return rows; },
        state: function() { return {page: currentPage, total: total, loaded: rows.length, loading: loading, error: loadError}; },
        refresh: renderWindow,
        setData: function(data, meta) {
            requestId++;
            loading = false;
            rows = data || [];
            total = meta && meta.total !== undefined ? parseInt(meta.total, 10) || 0 : rows.length;
            currentPage = meta && meta.page ? parseInt(meta.page, 10) || 1 : 1;
            loaded = true;
            exhausted = false;
            loadError = null;
            lastFailedRequest = null;
            body.scrollTop(0);
            showState(null);
            renderWindow();
        },
        loadPage: function(page, append) {
            if (!settings.url || typeof fetch !== 'function' || loading) return;
            var currentRequest = ++requestId;
            loading = true;
            loadError = null;
            if (!append) exhausted = false;
            lastFailedRequest = {page: page, append: !!append};
            showState('loading', typeof t === 'function' ? t('common.loading') : 'Loading...');
            var url = settings.url;
            var request = settings.request || {};
            var sep = url.indexOf('?') > -1 ? '&' : '?';
            url += sep + (request.pageName || 'page') + '=' + encodeURIComponent(page)
                + '&' + (request.limitName || 'page_size') + '=' + encodeURIComponent(settings.pageSize);
            var headers = Object.assign({}, settings.headers || {});
            var token = getToken();
            if (token && !headers.Authorization) headers.Authorization = 'Bearer ' + token;
            fetch(url, {credentials: 'include', headers: headers})
                .then(function(response) {
                    if (response.status === 401) handleLoginExpired({code: 401}, null);
                    if (!response.ok) throw new Error((typeof t === 'function' ? t('common.loadFailed') : 'Load failed') + ' (' + response.status + ')');
                    return response.json();
                })
                .then(function(payload) {
                    if (currentRequest !== requestId) return;
                    if (payload && payload.code !== undefined && payload.code !== 0 && payload.code !== 200) {
                        throw new Error(payload.msg || 'Request failed');
                    }
                    applyPayload(payload, !!append);
                })
                .catch(function(error) {
                    if (currentRequest !== requestId) return;
                    loadError = error;
                    showState('error', (error && error.message) || (typeof t === 'function' ? t('common.loadFailed') : 'Load failed'));
                    if (typeof settings.error === 'function') settings.error(error);
                })
                .finally(function() { if (currentRequest === requestId) loading = false; });
        },
        retry: function() {
            if (!lastFailedRequest) return;
            var target = lastFailedRequest;
            loadError = null;
            instance.loadPage(target.page, target.append);
        },
        allColumns: function() { return allColumns.slice(); },
        columns: function() { return columns.slice(); },
        setColumnConfig: function(nextConfig) {
            columnConfig.order = Array.isArray(nextConfig && nextConfig.order) ? nextConfig.order : columnConfig.order;
            columnConfig.hidden = Array.isArray(nextConfig && nextConfig.hidden) ? nextConfig.hidden : columnConfig.hidden;
            if (nextConfig && nextConfig.widths && typeof nextConfig.widths === 'object') {
                columnConfig.widths = Object.assign({}, columnConfig.widths, nextConfig.widths);
            }
            applyColumnConfig();
            persistWidths();
            renderHead();
            renderWindow();
        },
        openColumnSettings: function() { if (storageKey) openColumnSettings(); }
    };

    body.css('height', typeof settings.height === 'number' ? settings.height + 'px' : settings.height);
    renderHead();
    body.append(topSpacer).append(list).append(bottomSpacer);
    root.append(head).append(body).append(state);
    $(settings.elem).html(root);

    function openColumnSettings() {
        var text = function(key, fallback) {
            return typeof t === 'function' ? t(key) : fallback;
        };
        var rows = allColumns.map(function(col, index) {
            var key = columnKey(col);
            var visible = columns.indexOf(col) > -1;
            return '<div class="layuix-column-config-item" data-key="' + escapeHtml(key) + '">'
                + '<label><input type="checkbox"' + (visible ? ' checked' : '') + '> ' + escapeHtml(col.title || key) + '</label>'
                + '<span><button type="button" class="layui-btn layui-btn-xs layui-btn-primary column-move-up"><i class="layui-icon layui-icon-up"></i></button>'
                + '<button type="button" class="layui-btn layui-btn-xs layui-btn-primary column-move-down"><i class="layui-icon layui-icon-down"></i></button></span>'
                + '</div>';
        }).join('');
        LayuiUI.dialog({
            title: text('virtual.columnSettings', 'Column settings'),
            area: ['360px', 'auto'],
            btn: [text('common.save', 'Save'), text('common.cancel', 'Cancel')],
            content: '<div class="layuix-column-config">' + rows + '</div>',
            success: function(dialogLayero) {
                var $layero = $(dialogLayero);
                $layero.off('click.layuixColumnMove').on('click.layuixColumnMove', '.column-move-up, .column-move-down', function() {
                    var $item = $(this).closest('.layuix-column-config-item');
                    var $target = $(this).hasClass('column-move-up') ? $item.prev() : $item.next();
                    if ($target.length) {
                        $(this).hasClass('column-move-up') ? $item.insertBefore($target) : $item.insertAfter($target);
                    }
                });
            },
            yes: function(index, layero) {
                var orderedKeys = [];
                var visibleKeys = [];
                $(layero).find('.layuix-column-config-item').each(function() {
                    var key = $(this).data('key');
                    orderedKeys.push(key);
                    if ($(this).find('input[type="checkbox"]').first().prop('checked')) visibleKeys.push(key);
                });
                var hidden = orderedKeys.filter(function(key) { return visibleKeys.indexOf(key) < 0; });
                if (!visibleKeys.length) {
                    if (window.layer) window.layer.msg(typeof t === 'function' ? t('virtual.keepOneColumn') : 'Keep at least one column visible', {icon: 2});
                    return false;
                }
                instance.setColumnConfig({order: orderedKeys, hidden: hidden});
                layer.close(index);
            }
        });
    }

    body.off('scroll.layuixVirtual').on('scroll.layuixVirtual', renderWindow);
    head.off('mousedown.layuixVirtualResize').on('mousedown.layuixVirtualResize', '.layuix-virtual-resizer', function(e) {
        if (!storageKey) return;
        e.preventDefault();
        e.stopPropagation();
        var handle = $(this);
        var key = String(handle.data('key'));
        var colIndex = allColumns.findIndex(function(col, index) { return columnKey(col) === key; });
        if (colIndex < 0) return;
        var startX = e.clientX;
        var startWidth = parseInt(allColumns[colIndex].width, 10) || 120;
        $(document).on('mousemove.layuixVirtualResize', function(moveEvent) {
            allColumns[colIndex].width = Math.min(600, Math.max(60, startWidth + moveEvent.clientX - startX));
            renderHead();
            renderWindow();
        });
        $(document).one('mouseup.layuixVirtualResize', function() {
            $(document).off('mousemove.layuixVirtualResize');
            persistWidths();
            renderHead();
        });
    });
    head.off('click.layuixColumnSettings').on('click.layuixColumnSettings', '.layuix-virtual-column-settings', openColumnSettings);
    renderWindow();

    if (settings.url && typeof fetch === 'function') {
        instance.loadPage(currentPage, false);
    }
    return instance;
}

var PAGE_PERMISSION_MAP = {
    '/static/layui/pages/dashboard.html': 'dashboard:view',
    '/static/layui/pages/menu.html': 'menu:view',
    '/static/layui/pages/role.html': 'role:view',
    '/static/layui/pages/user.html': 'user:view',
    '/static/layui/pages/log.html': 'log:view',
    '/static/layui/pages/config.html': 'config:view',
    '/static/layui/pages/dict.html': 'dict:view',
    '/static/layui/pages/permission.html': 'permission:view',
    '/static/layui/pages/dept.html': 'dept:view',
    '/static/layui/pages/position.html': 'position:view',
    '/static/layui/pages/region.html': 'region:view',
    '/static/layui/pages/member-level.html': 'member_level:view',
    '/static/layui/pages/ai-config.html': 'ai_config:view',
    '/static/layui/pages/ai-capabilities.html': 'ai_config:view',
    '/static/layui/pages/monitor.html': 'server:view',
    '/static/layui/pages/ops-automation.html': 'server:view',
    '/static/layui/pages/server.html': 'server:view',
    '/static/layui/pages/log-analysis.html': 'server:view_log',
    '/static/layui/pages/server-terminal.html': 'server:terminal_shell',
    '/static/layui/pages/abac.html': 'abac:view',
    '/static/layui/pages/abac-debug.html': 'abac:debug',
    '/static/layui/pages/scope.html': 'scope:view',
    '/static/layui/pages/constraints.html': 'constraint:view',
    '/static/layui/pages/profile.html': 'profile:view',
    '/static/layui/pages/token.html': 'token:view',
    '/static/layui/pages/position-change.html': 'position_change:view',
    '/static/layui/pages/plugin-dependencies.html': 'plugin:view',
    '/static/layui/pages/message.html': 'message:view',
    '/static/layui/pages/theme-editor.html': 'theme:view',
    '/static/layui/pages/oidc-settings.html': 'oidc:manage',
    '/static/layui/pages/oauth2-settings.html': 'oauth2:manage',
    '/static/layui/pages/tenant-settings.html': 'tenant:manage',
    '/static/layui/pages/batch-task.html': 'batch:view',
    '/static/layui/pages/job-level.html': 'job_level:view',
    '/static/layui/pages/frontend.html': 'frontend:view',
    '/static/permission_demo/pages/order.html': 'permission_demo:view',
    '/static/store/pages/product.html': 'product:view',
    '/static/store/pages/category.html': 'category:view',
    '/static/store/pages/order.html': 'store_order:view'
};

function currentUserPermissions() {
    var root = window.parent && window.parent !== window ? window.parent : window;
    var user = root.currentUser || window.currentUser || {};
    return user.permissions || [];
}

// 当前用户信息请求缓存，避免多个页面初始化时并发重复请求
var currentUserFetch = null;

// 等待当前用户信息就绪后再渲染依赖权限的表格，避免工具栏按空权限渲染
function ensureCurrentUser(callback) {
    var root = window.parent && window.parent !== window ? window.parent : window;
    var user = root.currentUser || window.currentUser;
    var done = function(data) { if (typeof callback === 'function') callback(data || {}); };
    if (user && user.permissions) {
        done(user);
        return;
    }
    if (typeof fetch !== 'function') {
        done({});
        return;
    }
    if (!currentUserFetch) {
        currentUserFetch = fetch('/admin/api/rbac/userinfo/', userinfoFetchOptions())
            .then(function(response) { return response.ok ? response.json() : {code: 401}; })
            .then(function(res) {
                var data = res && res.code === 200 ? res.data : null;
                if (data && data.permissions) {
                    root.currentUser = data;
                    window.currentUser = data;
                }
                currentUserFetch = null;
                return data || {};
            })
            .catch(function() {
                currentUserFetch = null;
                return {};
            });
    }
    currentUserFetch.then(done);
}

/**
 * 统一处理 [data-permission] 元素：等当前用户信息就绪后，无权限的直接隐藏。
 * 页面无需再各自写一遍权限按钮过滤逻辑。
 */
function applyDataPermissions(root) {
    var scope = root || document;
    var nodes = scope.querySelectorAll ? scope.querySelectorAll('[data-permission]') : [];
    if (!nodes.length) return;
    ensureCurrentUser(function() {
        var hasPerm = (window.LayuiUI && window.LayuiUI.hasPerm) || hasPagePermission;
        Array.prototype.forEach.call(nodes, function(el) {
            var code = el.getAttribute('data-permission');
            if (!code || hasPerm(code)) {
                el.classList.remove('permission-hidden');
                // 只恢复由本函数隐藏过的元素，避免覆盖页面自身的样式。
                if (el.__permissionHiddenByCommon) {
                    el.style.display = el.__permissionPrevDisplay || '';
                    delete el.__permissionHiddenByCommon;
                    delete el.__permissionPrevDisplay;
                }
                return;
            }
            if (!el.__permissionHiddenByCommon) {
                el.__permissionPrevDisplay = el.style.display;
                el.__permissionHiddenByCommon = true;
            }
            el.classList.add('permission-hidden');
            el.style.display = 'none';
        });
    });
}

function requiredPagePermission(path) {
    var clean = String(path || location.pathname).split('?')[0].split('#')[0];
    var map = PAGE_PERMISSION_MAP;
    var root = window.parent && window.parent !== window ? window.parent : window;
    if (root.currentUser && root.currentUser.page_permissions) {
        // 用户自定义映射只覆盖同名页面，不能抹掉内置页面（如后台终端）的权限要求。
        map = Object.assign({}, PAGE_PERMISSION_MAP, root.currentUser.page_permissions);
    }
    if (map[clean]) return map[clean];
    var file = clean.split('/').pop();
    for (var key in map) {
        if (key.split('/').pop() === file) return map[key];
    }
    return '';
}

function enforcePagePermission() {
    var path = location.pathname;
    if (path.indexOf('/static/') !== 0) return true;
    var publicPages = ['/static/layui/pages/register.html', '/static/layui/pages/404.html'];
    if (publicPages.indexOf(path) > -1) return true;
    var required = requiredPagePermission(path);
    if (!required) {
        deny();
        return false;
    }

    function deny() {
        document.body.innerHTML = '<div class="layuix-page-denied"><i class="layui-icon layui-icon-close-fill"></i><h2>'
            + escapeHtml((typeof t === 'function' ? t('common.noPermission') : '无权限访问'))
            + '</h2><p>' + escapeHtml(required) + '</p></div>';
    }

    function check(user) {
        if (user) {
            try {
                (root === window ? window : root).currentUser = user;
            } catch (e) {}
        }
        if (user && (user.is_superuser || (user.permissions || []).indexOf(required) > -1)) return true;
        deny();
        return false;
    }

    var root = window.parent && window.parent !== window ? window.parent : window;
    var user = root.currentUser || window.currentUser;
    if (user && user.permissions) return check(user);
    if (typeof fetch !== 'function') { deny(); return false; }
    fetch('/admin/api/rbac/userinfo/', userinfoFetchOptions())
        .then(function(response) { return response.ok ? response.json() : {code: 401}; })
        .then(function(res) { check(res && res.code === 200 ? res.data : null); })
        .catch(function() { deny(); });
    return true;
}

/**
 * 运维批量执行幂等键：同一用户、同一批目标和命令在 10 秒窗口内复用同一键。
 * 避免双击、网络重试或多标签页重复提交导致远程命令重复执行。
 */
function opsIdempotencyKey(params) {
    var user = window.currentUser || (window.parent && window.parent.currentUser) || {};
    var raw = JSON.stringify({
        user: user.id || user.pk || 0,
        server_ids: params.server_ids,
        command: params.command,
        timeout: params.timeout,
        bucket: Math.floor(Date.now() / 10000)
    });
    var hash = 2166136261;
    for (var i = 0; i < raw.length; i++) {
        hash ^= raw.charCodeAt(i);
        hash = Math.imul(hash, 16777619) >>> 0;
    }
    return 'batch-' + hash.toString(16).padStart(8, '0');
}

/**
 * 可搜索的 Layui 图标选择器，与菜单管理弹窗保持一致。
 * 通过 LayuiUI.iconPicker({ value, onSelect }) 调用。
 */
var LAYUI_ICON_NAMES = [
    'layui-icon-home', 'layui-icon-app', 'layui-icon-template', 'layui-icon-template-1',
    'layui-icon-component', 'layui-icon-layouts', 'layui-icon-list', 'layui-icon-table',
    'layui-icon-tree', 'layui-icon-tabs', 'layui-icon-console', 'layui-icon-util',
    'layui-icon-layer', 'layui-icon-carousel', 'layui-icon-user', 'layui-icon-username',
    'layui-icon-password', 'layui-icon-auz', 'layui-icon-friends', 'layui-icon-group',
    'layui-icon-male', 'layui-icon-female', 'layui-icon-logout', 'layui-icon-file',
    'layui-icon-file-b', 'layui-icon-folder', 'layui-icon-folder-open', 'layui-icon-read',
    'layui-icon-note', 'layui-icon-log', 'layui-icon-survey', 'layui-icon-form',
    'layui-icon-edit', 'layui-icon-delete', 'layui-icon-add-1', 'layui-icon-add-circle',
    'layui-icon-add-circle-fine', 'layui-icon-addition', 'layui-icon-subtraction',
    'layui-icon-reduce-circle', 'layui-icon-close', 'layui-icon-close-fill', 'layui-icon-clear',
    'layui-icon-ok', 'layui-icon-ok-circle', 'layui-icon-refresh', 'layui-icon-refresh-1',
    'layui-icon-refresh-3', 'layui-icon-backspace', 'layui-icon-set', 'layui-icon-set-fill',
    'layui-icon-set-sm', 'layui-icon-engine', 'layui-icon-theme', 'layui-icon-senior',
    'layui-icon-release', 'layui-icon-about', 'layui-icon-help', 'layui-icon-tips',
    'layui-icon-tips-fill', 'layui-icon-search', 'layui-icon-find-fill', 'layui-icon-upload',
    'layui-icon-upload-drag', 'layui-icon-upload-circle', 'layui-icon-download-circle',
    'layui-icon-layim-download', 'layui-icon-layim-uploadfile', 'layui-icon-export',
    'layui-icon-transfer', 'layui-icon-chart', 'layui-icon-chart-screen', 'layui-icon-cols',
    'layui-icon-print', 'layui-icon-shrink-right', 'layui-icon-spread-left', 'layui-icon-prev',
    'layui-icon-next', 'layui-icon-prev-circle', 'layui-icon-down', 'layui-icon-up',
    'layui-icon-left', 'layui-icon-right', 'layui-icon-top', 'layui-icon-return',
    'layui-icon-triangle-r', 'layui-icon-triangle-d', 'layui-icon-more', 'layui-icon-more-vertical',
    'layui-icon-picture', 'layui-icon-picture-fine', 'layui-icon-camera', 'layui-icon-camera-fill',
    'layui-icon-video', 'layui-icon-play', 'layui-icon-pause', 'layui-icon-headset',
    'layui-icon-voice', 'layui-icon-speaker', 'layui-icon-music', 'layui-icon-mute',
    'layui-icon-mike', 'layui-icon-sound', 'layui-icon-chat', 'layui-icon-dialogue',
    'layui-icon-email', 'layui-icon-notice', 'layui-icon-reply-fill', 'layui-icon-menu-fill',
    'layui-icon-share', 'layui-icon-at', 'layui-icon-rss', 'layui-icon-login-weibo',
    'layui-icon-login-qq', 'layui-icon-login-wechat', 'layui-icon-gitee', 'layui-icon-github',
    'layui-icon-date', 'layui-icon-time', 'layui-icon-location', 'layui-icon-flag',
    'layui-icon-lock', 'layui-icon-key', 'layui-icon-vercode', 'layui-icon-disabled',
    'layui-icon-cellphone', 'layui-icon-cellphone-fine', 'layui-icon-android', 'layui-icon-ios',
    'layui-icon-windows', 'layui-icon-chrome', 'layui-icon-firefox', 'layui-icon-edge',
    'layui-icon-ie', 'layui-icon-bluetooth', 'layui-icon-wifi', 'layui-icon-cart',
    'layui-icon-cart-simple', 'layui-icon-rmb', 'layui-icon-dollar', 'layui-icon-diamond',
    'layui-icon-gift', 'layui-icon-website', 'layui-icon-code-circle', 'layui-icon-link',
    'layui-icon-unlink', 'layui-icon-screen-full', 'layui-icon-screen-restore',
    'layui-icon-fonts-del', 'layui-icon-fonts-html', 'layui-icon-fonts-code',
    'layui-icon-fonts-strong', 'layui-icon-fonts-u', 'layui-icon-fonts-i',
    'layui-icon-fonts-clear', 'layui-icon-align-left', 'layui-icon-align-center',
    'layui-icon-align-right', 'layui-icon-star', 'layui-icon-star-fill', 'layui-icon-rate',
    'layui-icon-rate-solid', 'layui-icon-rate-half', 'layui-icon-snowflake', 'layui-icon-leaf',
    'layui-icon-fire', 'layui-icon-water', 'layui-icon-light', 'layui-icon-moon',
    'layui-icon-heart', 'layui-icon-heart-fill', 'layui-icon-bot', 'layui-icon-face-smile',
    'layui-icon-face-smile-b', 'layui-icon-face-smile-fine', 'layui-icon-face-cry',
    'layui-icon-face-surprised', 'layui-icon-error', 'layui-icon-success', 'layui-icon-question',
    'layui-icon-loading', 'layui-icon-loading-1', 'layui-icon-circle', 'layui-icon-circle-dot',
    'layui-icon-indeterminate', 'layui-icon-radio', 'layui-icon-slider', 'layui-icon-praise',
    'layui-icon-tread', 'layui-icon-layim-theme', 'layui-icon-test', 'layui-icon-service',
    'layui-icon-templeate-1'
];

function openStandardIconPicker(options) {
    var settings = Object.assign({}, options || {});
    var api = _getLayui();
    var layer = api && api.layer;
    var $ = (api && api.$) || window.jQuery;
    if (!layer || !$) return null;
    var content = '<div class="ui-icon-picker">'
        + '<input type="search" id="uiIconSearchInput" class="layui-input ui-icon-search"'
        + ' placeholder="' + t('menu.iconPicker.placeholder') + '" autocomplete="off" aria-label="' + t('menu.iconPicker.title') + '">'
        + '<div id="uiIconGrid" class="ui-icon-grid"></div></div>';
    var height = Math.min(520, window.innerHeight - 80);
    var index = openStandardDialog({
        type: 1,
        title: t('menu.iconPicker.title'),
        area: ['580px', height + 'px'],
        maxHeight: height + 'px',
        content: content,
        btn: [],
        success: function(layero) {
            var $root = $(layero);
            function renderIcons(keyword) {
                var word = String(keyword || '').trim().toLowerCase();
                var filtered = word
                    ? LAYUI_ICON_NAMES.filter(function(icon) { return icon.indexOf(word) > -1; })
                    : LAYUI_ICON_NAMES;
                var html = filtered.map(function(icon) {
                    return '<button type="button" class="ui-icon-item'
                        + (icon === settings.value ? ' ui-icon-item--active' : '')
                        + '" data-icon="' + escapeHtml(icon) + '" title="' + escapeHtml(icon) + '">'
                        + '<i class="layui-icon ' + escapeHtml(icon) + '"></i></button>';
                }).join('');
                $root.find('#uiIconGrid').html(
                    html || '<div class="ui-icon-empty">' + t('menu.iconPicker.noMatch') + '</div>'
                );
            }
            renderIcons('');
            $root.find('#uiIconSearchInput').on('input', function() {
                renderIcons($(this).val());
            });
            $root.on('click', '.ui-icon-item', function() {
                var icon = $(this).data('icon');
                if (typeof settings.onSelect === 'function') settings.onSelect(icon);
                layer.close(index);
            });
        }
    });
    return index;
}

/** 从当前主题变量读取图表色板，避免 ECharts canvas 无法解析 var(--x)。 */
function getChartPalette() {
    var style = window.getComputedStyle(document.documentElement);
    function read(name, fallback) {
        var value = style.getPropertyValue(name);
        return value ? String(value).trim() : fallback;
    }
    return {
        primary: read('--primary-color', '#1E9FFF'),
        success: read('--success-color', '#5FB878'),
        warning: read('--warning-color', '#FFB800'),
        danger: read('--danger-color', '#FF5722'),
        text: read('--text-primary', '#333333'),
        muted: read('--text-secondary', '#64748B'),
        border: read('--border-color', '#E2E8F0'),
        surface: read('--card-bg', '#FFFFFF'),
        withAlpha: function(color, alpha) {
            var match = /^#([0-9a-fA-F]{6})$/.exec(String(color || ''));
            if (!match) return color;
            var value = parseInt(match[1], 16);
            return 'rgba(' + ((value >> 16) & 255) + ',' + ((value >> 8) & 255)
                + ',' + (value & 255) + ',' + alpha + ')';
        }
    };
}

/** 密码输入框可见性切换；按钮通过 data-password-toggle="#inputId" 指向目标输入框。 */
function enablePasswordToggles(root) {
    var scope = root || document;
    var buttons = scope.querySelectorAll
        ? scope.querySelectorAll('[data-password-toggle]') : [];
    function label(key, fallback) {
        return typeof t === 'function' ? t(key) : fallback;
    }
    Array.prototype.forEach.call(buttons, function(button) {
        if (button.__passwordToggleBound) return;
        button.__passwordToggleBound = true;
        function apply(visible) {
            var text = label(visible ? 'common.hide' : 'common.show', visible ? '隐藏' : '显示');
            var aria = label(visible ? 'common.hidePassword' : 'common.showPassword',
                visible ? '隐藏密码' : '显示密码');
            button.textContent = text;
            button.setAttribute('aria-label', aria);
            button.setAttribute('title', aria);
            button.setAttribute('aria-pressed', visible ? 'true' : 'false');
        }
        apply(false);
        button.addEventListener('click', function(event) {
            event.preventDefault();
            var selector = button.getAttribute('data-password-toggle');
            var input = selector ? scope.querySelector(selector) : null;
            if (!input) return;
            var visible = input.type === 'password';
            input.type = visible ? 'text' : 'password';
            apply(visible);
            input.focus();
        });
    });
}

// 详情弹窗：服务器、凭据、执行详情等统一使用同一套只读表单布局。
function openDetailDialog(config) {
    var settings = config || {};
    var rows = settings.rows || [];
    var html = '<div class="ops-detail-dialog">';
    rows.forEach(function(row) {
        var label = row.labelHtml ? row.label : escapeHtml(row.label || '');
        var value = row.html ? row.value : escapeHtml(String(row.value == null || row.value === '' ? '-' : row.value));
        html += '<div class="ops-detail-row">' +
            '<span class="ops-detail-label">' + label + '</span>' +
            '<div class="ops-detail-value">' + value + '</div></div>';
    });
    (settings.blocks || []).forEach(function(block) {
        html += '<section class="ops-detail-section">';
        if (block.title) html += '<div class="ops-detail-section__title">' + escapeHtml(block.title) + '</div>';
        var body = block.html ? block.content : escapeHtml(String(block.content || '-'));
        html += '<div class="ops-detail-value' + (block.pre ? ' ops-detail-value--pre' : '') + '">' + body + '</div></section>';
    });
    html += '</div>';
    return window.LayuiUI.dialog({
        type: 1,
        title: settings.title || (typeof t === 'function' ? t('common.view') : 'View'),
        area: [settings.width || '720px', 'auto'],
        maxHeight: settings.maxHeight || '80vh',
        content: html,
        btn: settings.btn || [(typeof t === 'function' ? t('common.cancel') : 'Cancel')]
    });
}

// 标签式多选下拉：角色选择、目标服务器选择等统一复用同一套实现。
function renderTagMultiSelect(containerId, options, initialSelectedIds, config) {
    var api = _getLayui();
    var $ = (api && api.$) || window.jQuery || window.$;
    if (!$ || typeof $ !== 'function') return null;
    var $container = typeof containerId === 'string' ? $('#' + containerId) : $(containerId);
    if (!$container || !$container.length) return null;
    var settings = config || {};
    var values = new Map();
    (options || []).forEach(function(option) {
        values.set(String(option.id), option);
    });
    var selected = [];
    (initialSelectedIds || []).forEach(function(id) {
        var key = String(id);
        if (values.has(key) && selected.indexOf(key) === -1) selected.push(key);
    });

    var hiddenName = settings.hiddenName || '';
    var placeholder = settings.placeholder || (typeof t === 'function' ? t('common.pleaseSelect') : '请选择');
    var html = '<div class="ops-multi-select">' +
        '<div class="ops-multi-select__control" role="combobox" aria-expanded="false" tabindex="0">' +
            '<div class="ops-multi-select__tags"></div>' +
            '<span class="ops-multi-select__placeholder">' + escapeHtml(placeholder) + '</span>' +
            '<i class="layui-edge"></i>' +
        '</div>' +
        '<dl class="ops-multi-select__menu" role="listbox"></dl>';
    if (hiddenName) {
        html += '<input type="hidden" class="ops-multi-select__value" name="' + escapeHtml(hiddenName) + '">';
    }
    if (settings.warning) html += '<div class="ops-multi-select__warning sod-warning" data-blocked="0"></div>';
    html += '</div>';
    $container.html(html);

    var $select = $container.find('.ops-multi-select');
    var $control = $select.find('.ops-multi-select__control');
    var $tags = $select.find('.ops-multi-select__tags');
    var $placeholder = $select.find('.ops-multi-select__placeholder');
    var $menu = $select.find('.ops-multi-select__menu');
    var $hidden = $select.find('.ops-multi-select__value');
    var namespace = '.tagMultiSelect_' + String(containerId).replace(/[^a-zA-Z0-9]/g, '_');

    function getSelectedIds() {
        return selected.map(function(key) {
            return values.has(key) ? values.get(key).id : key;
        });
    }
    function setOpen(isOpen) {
        $select.toggleClass('is-open', isOpen);
        $control.attr('aria-expanded', isOpen ? 'true' : 'false');
        if (isOpen) {
            $('.ops-multi-select').not($select).removeClass('is-open')
                .find('.ops-multi-select__control').attr('aria-expanded', 'false');
        }
    }
    function render() {
        $tags.html(selected.map(function(key) {
            var option = values.get(key) || {id: key, name: key};
            return '<span class="ops-multi-select__tag">' +
                '<span class="ops-multi-select__tag-label">' + escapeHtml(option.name) + '</span>' +
                '<i class="layui-icon layui-icon-close ops-multi-select__tag-remove" data-id="' + escapeHtml(key) + '" aria-label="' + escapeHtml((typeof t === 'function' ? t('common.remove') : 'Remove') + ' ' + option.name) + '"></i></span>';
        }).join(''));
        $placeholder.css('display', selected.length ? 'none' : '');
        $menu.html((options || []).length ? options.map(function(option) {
            var key = String(option.id);
            var active = selected.indexOf(key) > -1;
            return '<dd class="ops-multi-select__option' + (active ? ' is-selected' : '') + '" data-id="' + escapeHtml(key) + '" role="option" aria-selected="' + (active ? 'true' : 'false') + '">' +
                '<span>' + escapeHtml(option.name) + '</span>' +
                (option.meta ? '<span class="ops-multi-select__option-meta">' + escapeHtml(option.meta) + '</span>' : '') + '</dd>';
        }).join('') : '<div class="ops-multi-select__empty">' + escapeHtml((typeof I18N !== 'undefined' && I18N.trSource) ? I18N.trSource('暂无可选项') : '暂无可选项') + '</div>');
        if ($hidden.length) $hidden.val(selected.join(','));
    }
    function notify() {
        render();
        if (typeof settings.onChange === 'function') settings.onChange(getSelectedIds(), $select);
    }
    function toggle(key) {
        var index = selected.indexOf(key);
        if (index > -1) selected.splice(index, 1);
        else selected.push(key);
        notify();
    }

    $control.off('click' + namespace).on('click' + namespace, function() {
        setOpen(!$select.hasClass('is-open'));
    });
    $control.off('keydown' + namespace).on('keydown' + namespace, function(event) {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setOpen(true);
        } else if (event.key === 'Escape') {
            setOpen(false);
        }
    });
    $tags.off('click' + namespace, '[data-id]').on('click' + namespace, '[data-id]', function(event) {
        event.stopPropagation();
        toggle(String($(this).attr('data-id')));
    });
    $menu.off('click' + namespace, '[data-id]').on('click' + namespace, '[data-id]', function(event) {
        event.stopPropagation();
        toggle(String($(this).attr('data-id')));
    });
    $(document).off('click' + namespace + ' keydown' + namespace)
        .on('click' + namespace, function(event) {
            if (!$(event.target).closest('.ops-multi-select').length) setOpen(false);
        })
        .on('keydown' + namespace, function(event) {
            if (event.key === 'Escape') setOpen(false);
        });

    render();
    return {
        getSelectedIds: getSelectedIds,
        getSelectedValues: function() { return selected.slice(); },
        setSelectedIds: function(ids) {
            selected = [];
            (ids || []).forEach(function(id) {
                var key = String(id);
                if (values.has(key) && selected.indexOf(key) === -1) selected.push(key);
            });
            notify();
        },
        setOptions: function(nextOptions) {
            options = nextOptions || [];
            values = new Map();
            options.forEach(function(option) { values.set(String(option.id), option); });
            selected = selected.filter(function(key) { return values.has(key); });
            notify();
        },
        setWarning: function(message) {
            $select.find('.ops-multi-select__warning').text(message || '');
        },
        destroy: function() {
            $(document).off('click' + namespace + ' keydown' + namespace);
        }
    };
}

window.LayuiUI = {
    standardPage: getStandardTablePage,
    listHeight: getStandardListHeight,
    containerTableHeight: getContainerTableHeight,
    hasPerm: hasPagePermission,
    confirmDelete: confirmDelete,
    tagMultiSelect: renderTagMultiSelect,
    detailDialog: openDetailDialog,
    syncSwitchHints: syncSwitchHints,
    passwordToggles: enablePasswordToggles,
    getChartPalette: getChartPalette,
    syncTableToolbarSpacing: syncTableToolbarSpacing,
    stretchAllStandardTables: stretchAllStandardTables,
    table: renderStandardTable,
    serverTable: renderServerTable,
    rowActions: renderRowActions,
    virtualTable: renderVirtualTable,
    dialog: openStandardDialog,
    iconPicker: openStandardIconPicker,
    icons: LAYUI_ICON_NAMES,
    enforcePagePermission: enforcePagePermission,
    requiredPagePermission: requiredPagePermission,
    ensureCurrentUser: ensureCurrentUser,
    applyDataPermissions: applyDataPermissions
};

// 筛选区原生 select 按最长选项文案自适应宽度，避免不同页面文案长度不一造成截断或过宽。
function autoSizeNativeSelects(root) {
    var scope = root && root.nodeType === 1 ? root : document;
    var selector = '.search-fields select[lay-ignore], .data-toolbar select[lay-ignore], .cap-filters select[lay-ignore], .search-fields select[data-auto-width], .data-toolbar select[data-auto-width], .cap-filters select[data-auto-width]';
    var selects = [];
    if (scope.matches && scope.matches(selector)) selects.push(scope);
    Array.prototype.push.apply(
        selects,
        scope.querySelectorAll ? scope.querySelectorAll(selector) : []
    );
    selects = selects.filter(function(select) {
        return !select.classList.contains('control-exempt') && !select.hasAttribute('data-control-exempt');
    });
    if (!selects.length) return;

    var canvas = document.createElement('canvas');
    var context = canvas.getContext && canvas.getContext('2d');
    selects.forEach(function(select) {
        if (!context) {
            select.style.width = 'auto';
            return;
        }
        var style = window.getComputedStyle(select);
        context.font = [style.fontStyle, style.fontWeight, style.fontSize, style.fontFamily]
            .filter(Boolean).join(' ');
        var textWidth = 0;
        Array.prototype.forEach.call(select.options, function(option) {
            textWidth = Math.max(textWidth, context.measureText(option.text || '').width);
        });
        var padding = (parseFloat(style.paddingLeft) || 0)
            + (parseFloat(style.paddingRight) || 0);
        var border = (parseFloat(style.borderLeftWidth) || 0)
            + (parseFloat(style.borderRightWidth) || 0);
        var arrow = Math.max(20, (parseFloat(style.fontSize) || 14) * 1.6);
        var width = Math.ceil(textWidth + padding + border + arrow) + 'px';
        var wrapper = select.nextElementSibling;
        if (wrapper && wrapper.classList && wrapper.classList.contains('layui-form-select')) {
            wrapper.style.width = width;
            var input = wrapper.querySelector('input');
            if (input) input.style.width = '100%';
        } else {
            select.style.width = width;
        }
    });
}

function initPageGuards() {
    enforcePagePermission();
    applyDataPermissions(document);
    autoSizeNativeSelects(document);
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initPageGuards);
} else {
    initPageGuards();
}

// 退出前清除本地令牌：兼容 base.html 动态构造后直接 submit() 的退出表单
function isLogoutTarget(el) {
    if (!el || !el.getAttribute) return false;
    var raw = el.getAttribute('data-logout-url') || el.action || '';
    return /\/logout(?:\/|$)/.test(String(raw));
}
document.addEventListener('submit', function(e) {
    if (isLogoutTarget(e.target)) clearLocalTokens();
}, true);
document.addEventListener('click', function(e) {
    var target = e.target.closest && e.target.closest('[data-logout-url]');
    if (isLogoutTarget(target)) clearLocalTokens();
}, true);

/**
 * 渲染页面中所有 {{ t(...) }} 占位符。
 * 不使用 eval：仅解析字符串字面量、t() 调用、参数数组、+ 拼接与 || 默认值。
 */
function renderI18n() {
    if (typeof I18N !== 'undefined' && typeof I18N.getLang === 'function') {
        I18N.getLang();
    }
    if (typeof t !== 'function') return;

    function splitTopLevel(input, delimiter) {
        var parts = [];
        var buffer = '';
        var quote = null;
        var depth = 0;
        for (var i = 0; i < input.length; i++) {
            var ch = input[i];
            if (quote) {
                buffer += ch;
                if (ch === quote && input[i - 1] !== '\\') quote = null;
                continue;
            }
            if (ch === '"' || ch === "'") {
                quote = ch;
                buffer += ch;
                continue;
            }
            if (ch === '(' || ch === '[' || ch === '{') {
                depth++;
                buffer += ch;
                continue;
            }
            if (ch === ')' || ch === ']' || ch === '}') {
                depth--;
                buffer += ch;
                continue;
            }
            if (depth === 0 && input.substr(i, delimiter.length) === delimiter) {
                parts.push(buffer);
                buffer = '';
                i += delimiter.length - 1;
                continue;
            }
            buffer += ch;
        }
        parts.push(buffer);
        return parts;
    }

    function parseLiteral(value) {
        var text = String(value).trim();
        var match = /^(['"])([\s\S]*)\1$/.exec(text);
        if (!match) return null;
        return match[2].replace(/\\(['"\\])/g, '$1');
    }

    function evaluate(expr) {
        var text = String(expr).trim();
        if (!text) return {value: text, key: null};

        var orParts = splitTopLevel(text, '||');
        if (orParts.length > 1) {
            var left = evaluate(orParts[0]);
            if (left.value !== '' && left.value !== left.key) return left;
            return evaluate(orParts.slice(1).join('||'));
        }

        var plusParts = splitTopLevel(text, '+');
        if (plusParts.length > 1) {
            return {
                value: plusParts.map(function(part) { return evaluate(part).value; }).join(''),
                key: null
            };
        }

        var callMatch = /^t\s*\(/.exec(text);
        if (callMatch && text.charAt(text.length - 1) === ')') {
            var inner = text.slice(callMatch[0].length, -1);
            var args = [];
            var callParts = splitTopLevel(inner, ',');
            var key = parseLiteral(callParts[0]);
            if (key !== null) {
                if (callParts.length > 1) {
                    var rawArgs = callParts.slice(1).join(',').trim();
                    if (rawArgs.charAt(0) === '[' && rawArgs.charAt(rawArgs.length - 1) === ']') {
                        var argText = rawArgs.slice(1, -1).trim();
                        args = argText ? splitTopLevel(argText, ',').map(function(item) {
                            return evaluate(item).value;
                        }) : [];
                    } else {
                        args = [evaluate(rawArgs).value];
                    }
                }
                return {value: t(key, args), key: key};
            }
        }

        var literal = parseLiteral(text);
        if (literal !== null) return {value: literal, key: null};
        return {value: text, key: null};
    }

    function translateText(value) {
        if (typeof value !== 'string' || value.indexOf('{{') === -1) return value;
        return value.replace(/\{\{([\s\S]*?)\}\}/g, function(match, expr) {
            if (!/^\s*t\s*\(/.test(expr)) return match;
            return evaluate(expr).value;
        });
    }

    var translatableAttrs = {
        placeholder: true, title: true, alt: true,
        'aria-label': true, 'lay-reqtext': true, 'lay-text': true,
        'data-title': true, 'data-content': true, 'data-tips': true
    };

    // 只替换文本节点和常用属性，不重写 body.innerHTML，避免销毁已绑定的事件与组件状态
    function walk(node) {
        if (!node) return;
        if (node.nodeType === 3) {
            var text = translateText(node.nodeValue);
            if (text !== node.nodeValue) node.nodeValue = text;
            return;
        }
        if (node.nodeType !== 1) return;
        var attrs = node.attributes;
        for (var i = 0; i < attrs.length; i++) {
            var attr = attrs[i];
            if (translatableAttrs[attr.name] || attr.name.indexOf('data-i18n') === 0) {
                var translated = translateText(attr.value);
                if (translated !== attr.value) attr.value = translated;
            }
        }
        var i18nKey = node.getAttribute('data-i18n');
        if (i18nKey && typeof t === 'function') {
            var translated = t(i18nKey);
            if (translated && translated !== i18nKey && node.textContent !== translated) {
                node.textContent = translated;
            }
        }
        ['placeholder', 'title'].forEach(function (attrName) {
            var key = node.getAttribute('data-i18n-' + attrName);
            if (!key || typeof t !== 'function') return;
            var value = t(key);
            if (value && value !== key) node.setAttribute(attrName, value);
        });

        for (var child = node.firstChild; child; child = child.nextSibling) {
            walk(child);
        }
    }
    walk(document.body);
    autoSizeNativeSelects(document);
}

/**
 * SSE (Server-Sent Events) 连接管理器
 * 支持Token认证，自动重连，降级到轮询
 */
var SSEManager = {
    evtSource: null,
    pollingTimer: null,
    isPolling: false,
    
    /**
     * 建立SSE连接
     * @param {string} url - SSE接口URL
     * @param {function} onMessage - 消息回调 function(data)
     * @param {function} onError - 错误回调 function(error)
     */
    connect: function(url, onMessage, onError) {
        var self = this;
        self.disconnect();

        function open(ticket) {
            var sseUrl = url;
            if (ticket) {
                sseUrl += (url.indexOf('?') > -1 ? '&' : '?') + 'stream_ticket=' + encodeURIComponent(ticket);
            }
            try {
                self.evtSource = new EventSource(sseUrl);
                self.evtSource.onmessage = function(e) {
                    try {
                        var res = JSON.parse(e.data);
                        if (res.code === 200 && res.data) {
                            onMessage(res.data);
                        } else if (res.code === 401) {
                            self.disconnect();
                            self.startPolling(url, onMessage);
                        }
                    } catch(err) {
                        console.error('SSE消息解析错误:', err);
                    }
                };
                self.evtSource.onerror = function(e) {
                    if (self.evtSource) {
                        self.evtSource.close();
                        self.evtSource = null;
                    }
                    if (!self.isPolling) self.startPolling(url, onMessage);
                    if (onError) onError(e);
                };
            } catch(err) {
                self.startPolling(url, onMessage);
            }
        }

        if (typeof getApi === 'function') {
            getApi('/admin/api/rbac/system/info/stream-ticket/', function(res) {
                open(res && res.code === 200 && res.data ? res.data.ticket : '');
            });
        } else {
            open('');
        }
    },
    
    /**
     * 启动轮询模式（降级方案）
     */
    startPolling: function(url, onMessage) {
        var self = this;
        if (self.isPolling) return;
        
        self.isPolling = true;
        console.log('🔄 启动5秒轮询模式');
        
        // 立即执行一次
        self.pollOnce(url, onMessage);
        
        // 每5秒执行一次
        self.pollingTimer = setInterval(function() {
            self.pollOnce(url, onMessage);
        }, 5000);
    },
    
    /**
     * 执行一次轮询
     */
    pollOnce: function(url, onMessage) {
        var token = getToken();
        var headers = {};
        
        if (token) {
            headers['Authorization'] = 'Bearer ' + token;
        }
        
        var _layui = _getLayui();
        var $ = _layui ? _layui.$ : (window.jQuery || window.$);
        if (!$ || !$.ajax) {
            console.error('轮询失败：未找到 ajax 实现');
            return;
        }
        $.ajax({
            url: url,
            method: 'GET',
            headers: headers,
            timeout: AJAX_TIMEOUT_MS,
            success: function(res) {
                if (res.code === 200 && res.data) {
                    onMessage(res.data);
                }
            },
            error: function(xhr) {
                console.error('轮询请求失败:', xhr.status);
                if (xhr.status === 401) {
                    console.error('认证失败，请重新登录');
                }
            }
        });
    },
    
    /**
     * 断开连接
     */
    disconnect: function() {
        var self = this;
        
        // 断开SSE
        if (self.evtSource) {
            self.evtSource.close();
            self.evtSource = null;
        }
        
        // 停止轮询
        if (self.pollingTimer) {
            clearInterval(self.pollingTimer);
            self.pollingTimer = null;
        }
        
        self.isPolling = false;
        console.log('🔌 SSE/轮询连接已断开');
    },
    
    /**
     * 获取当前连接状态
     */
    getStatus: function() {
        if (this.isPolling) return 'polling';
        if (this.evtSource) return 'sse';
        return 'disconnected';
    }
};

window.LayuiUI.realtime = SSEManager;

/**
 * 批量任务顶层进度条。
 * 作者：影子（Yingzi）
 */
(function () {
    'use strict';

    var STATES = {};
    var DEFAULT_CLOSE_DELAY = 1200;

    function rootDocument() {
        try {
            if (window.top && window.top.document && window.top.document.body) {
                return window.top.document;
            }
        } catch (e) {}
        return document;
    }

    function asText(value) {
        return value === undefined || value === null ? '' : String(value);
    }

    function clampPercent(value) {
        var raw = typeof value === 'string' ? value.replace('%', '').trim() : value;
        var number = parseFloat(raw);
        if (!isFinite(number)) return 0;
        return Math.max(0, Math.min(100, number));
    }

    function normalizeAutoClose(value) {
        if (value === false || value === 0 || value === '0' || value === 'false') return false;
        if (value === true || value === undefined || value === null || value === '') {
            return DEFAULT_CLOSE_DELAY;
        }
        var number = parseFloat(value);
        return isFinite(number) && number > 0 ? number : DEFAULT_CLOSE_DELAY;
    }

    function safeKey(value) {
        var key = asText(value);
        return (key || 'default').replace(/[^A-Za-z0-9_-]/g, '_');
    }

    function stateFor(options) {
        var key = safeKey(options && (options.id || options.key));
        if (!STATES[key]) {
            STATES[key] = {
                key: key,
                title: '批量任务',
                percent: 0,
                status: '',
                autoClose: DEFAULT_CLOSE_DELAY,
                finished: false,
                timer: null,
                element: null,
                refs: null
            };
        }
        return STATES[key];
    }

    function applyPatch(state, patch) {
        if (!patch || typeof patch !== 'object') return state;
        if (patch.title !== undefined) state.title = asText(patch.title);
        if (patch.percent !== undefined) state.percent = clampPercent(patch.percent);
        if (patch.status !== undefined) state.status = asText(patch.status);
        if (patch.autoClose !== undefined) state.autoClose = normalizeAutoClose(patch.autoClose);
        return state;
    }

    function ensureElement(state) {
        var doc = rootDocument();
        if (!doc || !doc.body) return null;

        var element = state.element;
        if (!element || !element.parentNode) {
            element = doc.getElementById('layui-ui-batch-progress-' + state.key);
        }
        if (!element) {
            element = doc.createElement('div');
            element.id = 'layui-ui-batch-progress-' + state.key;
            element.setAttribute('role', 'status');
            element.setAttribute('aria-live', 'polite');
            element.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:999999;box-sizing:border-box;'
                + 'padding:10px 16px;pointer-events:none;background:var(--card-bg,var(--bg-primary,#ffffff));'
                + 'border-bottom:1px solid var(--card-border,var(--border-color,#dee0e3));'
                + 'box-shadow:var(--shadow-sm,0 1px 2px rgba(0,0,0,.06));font-size:13px;'
                + 'color:var(--text-primary,#1f2329);';

            var meta = doc.createElement('div');
            meta.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:6px;';
            var title = doc.createElement('span');
            title.setAttribute('data-batch-role', 'title');
            title.style.cssText = 'font-weight:600;';
            var percent = doc.createElement('span');
            percent.setAttribute('data-batch-role', 'percent');
            percent.style.cssText = 'color:var(--text-secondary,#646a73);font-variant-numeric:tabular-nums;';
            meta.appendChild(title);
            meta.appendChild(percent);

            var track = doc.createElement('div');
            track.style.cssText = 'height:6px;border-radius:999px;overflow:hidden;background:var(--bg-tertiary,#e8e8e8);';
            var bar = doc.createElement('div');
            bar.setAttribute('data-batch-role', 'bar');
            bar.style.cssText = 'height:100%;width:0;background:var(--primary-color,#1e9fff);transition:width .2s ease;';
            track.appendChild(bar);

            var status = doc.createElement('div');
            status.setAttribute('data-batch-role', 'status');
            status.style.cssText = 'margin-top:5px;min-height:16px;color:var(--text-secondary,#646a73);';

            element.appendChild(meta);
            element.appendChild(track);
            element.appendChild(status);
            doc.body.appendChild(element);
        }

        state.element = element;
        if (!state.refs || !state.refs.title || !state.refs.percent || !state.refs.bar || !state.refs.status) {
            state.refs = {
                title: element.querySelector('[data-batch-role="title"]'),
                percent: element.querySelector('[data-batch-role="percent"]'),
                bar: element.querySelector('[data-batch-role="bar"]'),
                status: element.querySelector('[data-batch-role="status"]')
            };
        }
        return {doc: doc, element: element, refs: state.refs};
    }

    if (window.LayuiUI && typeof window.LayuiUI.batchProgress !== 'function') {
        window.LayuiUI.batchProgress = function (options) {
            var state = stateFor(options);
            var api = {key: state.key};
            applyPatch(state, options && typeof options === 'object' ? options : null);

            function close() {
                if (state.timer) {
                    clearTimeout(state.timer);
                    state.timer = null;
                }
                var element = state.element;
                if (element && element.parentNode) element.parentNode.removeChild(element);
                state.element = null;
                state.refs = null;
                state.started = false;
                state.finished = false;
                return api;
            }

            function render(patch) {
                applyPatch(state, patch);
                var view = ensureElement(state);
                if (!view) return api;
                var refs = view.refs;
                refs.title.textContent = state.title || '批量任务';
                refs.percent.textContent = Math.round(state.percent) + '%';
                refs.bar.style.width = state.percent + '%';
                refs.status.textContent = state.status;
                refs.status.style.display = state.status ? '' : 'none';
                return api;
            }

            function start(patch) {
                if (state.timer) {
                    clearTimeout(state.timer);
                    state.timer = null;
                }
                state.finished = false;
                applyPatch(state, patch || options);
                return render();
            }

            function update(value, statusText) {
                var patch = {};
                if (value && typeof value === 'object') {
                    patch = value;
                } else {
                    if (value !== undefined && value !== null && value !== '') patch.percent = value;
                    if (statusText !== undefined) patch.status = statusText;
                }
                return render(patch);
            }

            function finish(value, statusText) {
                var patch = {};
                if (value && typeof value === 'object') {
                    patch = value;
                } else {
                    if (value !== undefined && value !== null && value !== '') {
                        if (typeof value === 'number' || /^\d+(\.\d+)?%?$/.test(String(value))) {
                            patch.percent = value;
                        } else {
                            patch.status = value;
                        }
                    }
                    if (statusText !== undefined) patch.status = statusText;
                }
                if (patch.percent === undefined) patch.percent = 100;
                if (!patch.status && !state.status) patch.status = '已完成';
                applyPatch(state, patch);
                state.finished = true;
                render();
                if (state.timer) clearTimeout(state.timer);
                if (state.autoClose !== false) {
                    state.timer = setTimeout(close, state.autoClose);
                }
                return api;
            }

            api.start = start;
            api.update = update;
            api.finish = finish;
            api.render = render;
            api.close = close;
            return api;
        };
    }
})();
