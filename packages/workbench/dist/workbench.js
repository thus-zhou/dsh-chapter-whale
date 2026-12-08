var __create = Object.create;
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __getProtoOf = Object.getPrototypeOf;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __commonJS = (cb, mod) => function __require() {
  return mod || (0, cb[__getOwnPropNames(cb)[0]])((mod = { exports: {} }).exports, mod), mod.exports;
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
  // If the importer is in node compatibility mode or this is not an ESM
  // file that has been converted to a CommonJS file using a Babel-
  // compatible transform (i.e. "__esModule" has not been set), then set
  // "default" to the CommonJS "module.exports" for node compatibility.
  isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: true }) : target,
  mod
));

// node_modules/react/cjs/react.production.min.js
var require_react_production_min = __commonJS({
  "node_modules/react/cjs/react.production.min.js"(exports) {
    "use strict";
    var l = Symbol.for("react.element");
    var n = Symbol.for("react.portal");
    var p = Symbol.for("react.fragment");
    var q = Symbol.for("react.strict_mode");
    var r = Symbol.for("react.profiler");
    var t = Symbol.for("react.provider");
    var u = Symbol.for("react.context");
    var v = Symbol.for("react.forward_ref");
    var w = Symbol.for("react.suspense");
    var x = Symbol.for("react.memo");
    var y = Symbol.for("react.lazy");
    var z = Symbol.iterator;
    function A(a) {
      if (null === a || "object" !== typeof a) return null;
      a = z && a[z] || a["@@iterator"];
      return "function" === typeof a ? a : null;
    }
    var B = { isMounted: function() {
      return false;
    }, enqueueForceUpdate: function() {
    }, enqueueReplaceState: function() {
    }, enqueueSetState: function() {
    } };
    var C = Object.assign;
    var D = {};
    function E(a, b, e) {
      this.props = a;
      this.context = b;
      this.refs = D;
      this.updater = e || B;
    }
    E.prototype.isReactComponent = {};
    E.prototype.setState = function(a, b) {
      if ("object" !== typeof a && "function" !== typeof a && null != a) throw Error("setState(...): takes an object of state variables to update or a function which returns an object of state variables.");
      this.updater.enqueueSetState(this, a, b, "setState");
    };
    E.prototype.forceUpdate = function(a) {
      this.updater.enqueueForceUpdate(this, a, "forceUpdate");
    };
    function F() {
    }
    F.prototype = E.prototype;
    function G(a, b, e) {
      this.props = a;
      this.context = b;
      this.refs = D;
      this.updater = e || B;
    }
    var H = G.prototype = new F();
    H.constructor = G;
    C(H, E.prototype);
    H.isPureReactComponent = true;
    var I = Array.isArray;
    var J = Object.prototype.hasOwnProperty;
    var K = { current: null };
    var L = { key: true, ref: true, __self: true, __source: true };
    function M(a, b, e) {
      var d, c = {}, k = null, h = null;
      if (null != b) for (d in void 0 !== b.ref && (h = b.ref), void 0 !== b.key && (k = "" + b.key), b) J.call(b, d) && !L.hasOwnProperty(d) && (c[d] = b[d]);
      var g = arguments.length - 2;
      if (1 === g) c.children = e;
      else if (1 < g) {
        for (var f = Array(g), m = 0; m < g; m++) f[m] = arguments[m + 2];
        c.children = f;
      }
      if (a && a.defaultProps) for (d in g = a.defaultProps, g) void 0 === c[d] && (c[d] = g[d]);
      return { $$typeof: l, type: a, key: k, ref: h, props: c, _owner: K.current };
    }
    function N(a, b) {
      return { $$typeof: l, type: a.type, key: b, ref: a.ref, props: a.props, _owner: a._owner };
    }
    function O(a) {
      return "object" === typeof a && null !== a && a.$$typeof === l;
    }
    function escape(a) {
      var b = { "=": "=0", ":": "=2" };
      return "$" + a.replace(/[=:]/g, function(a2) {
        return b[a2];
      });
    }
    var P = /\/+/g;
    function Q(a, b) {
      return "object" === typeof a && null !== a && null != a.key ? escape("" + a.key) : b.toString(36);
    }
    function R(a, b, e, d, c) {
      var k = typeof a;
      if ("undefined" === k || "boolean" === k) a = null;
      var h = false;
      if (null === a) h = true;
      else switch (k) {
        case "string":
        case "number":
          h = true;
          break;
        case "object":
          switch (a.$$typeof) {
            case l:
            case n:
              h = true;
          }
      }
      if (h) return h = a, c = c(h), a = "" === d ? "." + Q(h, 0) : d, I(c) ? (e = "", null != a && (e = a.replace(P, "$&/") + "/"), R(c, b, e, "", function(a2) {
        return a2;
      })) : null != c && (O(c) && (c = N(c, e + (!c.key || h && h.key === c.key ? "" : ("" + c.key).replace(P, "$&/") + "/") + a)), b.push(c)), 1;
      h = 0;
      d = "" === d ? "." : d + ":";
      if (I(a)) for (var g = 0; g < a.length; g++) {
        k = a[g];
        var f = d + Q(k, g);
        h += R(k, b, e, f, c);
      }
      else if (f = A(a), "function" === typeof f) for (a = f.call(a), g = 0; !(k = a.next()).done; ) k = k.value, f = d + Q(k, g++), h += R(k, b, e, f, c);
      else if ("object" === k) throw b = String(a), Error("Objects are not valid as a React child (found: " + ("[object Object]" === b ? "object with keys {" + Object.keys(a).join(", ") + "}" : b) + "). If you meant to render a collection of children, use an array instead.");
      return h;
    }
    function S(a, b, e) {
      if (null == a) return a;
      var d = [], c = 0;
      R(a, d, "", "", function(a2) {
        return b.call(e, a2, c++);
      });
      return d;
    }
    function T(a) {
      if (-1 === a._status) {
        var b = a._result;
        b = b();
        b.then(function(b2) {
          if (0 === a._status || -1 === a._status) a._status = 1, a._result = b2;
        }, function(b2) {
          if (0 === a._status || -1 === a._status) a._status = 2, a._result = b2;
        });
        -1 === a._status && (a._status = 0, a._result = b);
      }
      if (1 === a._status) return a._result.default;
      throw a._result;
    }
    var U = { current: null };
    var V = { transition: null };
    var W = { ReactCurrentDispatcher: U, ReactCurrentBatchConfig: V, ReactCurrentOwner: K };
    function X() {
      throw Error("act(...) is not supported in production builds of React.");
    }
    exports.Children = { map: S, forEach: function(a, b, e) {
      S(a, function() {
        b.apply(this, arguments);
      }, e);
    }, count: function(a) {
      var b = 0;
      S(a, function() {
        b++;
      });
      return b;
    }, toArray: function(a) {
      return S(a, function(a2) {
        return a2;
      }) || [];
    }, only: function(a) {
      if (!O(a)) throw Error("React.Children.only expected to receive a single React element child.");
      return a;
    } };
    exports.Component = E;
    exports.Fragment = p;
    exports.Profiler = r;
    exports.PureComponent = G;
    exports.StrictMode = q;
    exports.Suspense = w;
    exports.__SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED = W;
    exports.act = X;
    exports.cloneElement = function(a, b, e) {
      if (null === a || void 0 === a) throw Error("React.cloneElement(...): The argument must be a React element, but you passed " + a + ".");
      var d = C({}, a.props), c = a.key, k = a.ref, h = a._owner;
      if (null != b) {
        void 0 !== b.ref && (k = b.ref, h = K.current);
        void 0 !== b.key && (c = "" + b.key);
        if (a.type && a.type.defaultProps) var g = a.type.defaultProps;
        for (f in b) J.call(b, f) && !L.hasOwnProperty(f) && (d[f] = void 0 === b[f] && void 0 !== g ? g[f] : b[f]);
      }
      var f = arguments.length - 2;
      if (1 === f) d.children = e;
      else if (1 < f) {
        g = Array(f);
        for (var m = 0; m < f; m++) g[m] = arguments[m + 2];
        d.children = g;
      }
      return { $$typeof: l, type: a.type, key: c, ref: k, props: d, _owner: h };
    };
    exports.createContext = function(a) {
      a = { $$typeof: u, _currentValue: a, _currentValue2: a, _threadCount: 0, Provider: null, Consumer: null, _defaultValue: null, _globalName: null };
      a.Provider = { $$typeof: t, _context: a };
      return a.Consumer = a;
    };
    exports.createElement = M;
    exports.createFactory = function(a) {
      var b = M.bind(null, a);
      b.type = a;
      return b;
    };
    exports.createRef = function() {
      return { current: null };
    };
    exports.forwardRef = function(a) {
      return { $$typeof: v, render: a };
    };
    exports.isValidElement = O;
    exports.lazy = function(a) {
      return { $$typeof: y, _payload: { _status: -1, _result: a }, _init: T };
    };
    exports.memo = function(a, b) {
      return { $$typeof: x, type: a, compare: void 0 === b ? null : b };
    };
    exports.startTransition = function(a) {
      var b = V.transition;
      V.transition = {};
      try {
        a();
      } finally {
        V.transition = b;
      }
    };
    exports.unstable_act = X;
    exports.useCallback = function(a, b) {
      return U.current.useCallback(a, b);
    };
    exports.useContext = function(a) {
      return U.current.useContext(a);
    };
    exports.useDebugValue = function() {
    };
    exports.useDeferredValue = function(a) {
      return U.current.useDeferredValue(a);
    };
    exports.useEffect = function(a, b) {
      return U.current.useEffect(a, b);
    };
    exports.useId = function() {
      return U.current.useId();
    };
    exports.useImperativeHandle = function(a, b, e) {
      return U.current.useImperativeHandle(a, b, e);
    };
    exports.useInsertionEffect = function(a, b) {
      return U.current.useInsertionEffect(a, b);
    };
    exports.useLayoutEffect = function(a, b) {
      return U.current.useLayoutEffect(a, b);
    };
    exports.useMemo = function(a, b) {
      return U.current.useMemo(a, b);
    };
    exports.useReducer = function(a, b, e) {
      return U.current.useReducer(a, b, e);
    };
    exports.useRef = function(a) {
      return U.current.useRef(a);
    };
    exports.useState = function(a) {
      return U.current.useState(a);
    };
    exports.useSyncExternalStore = function(a, b, e) {
      return U.current.useSyncExternalStore(a, b, e);
    };
    exports.useTransition = function() {
      return U.current.useTransition();
    };
    exports.version = "18.3.1";
  }
});

// node_modules/react/index.js
var require_react = __commonJS({
  "node_modules/react/index.js"(exports, module) {
    "use strict";
    if (true) {
      module.exports = require_react_production_min();
    } else {
      module.exports = null;
    }
  }
});

// node_modules/scheduler/cjs/scheduler.production.min.js
var require_scheduler_production_min = __commonJS({
  "node_modules/scheduler/cjs/scheduler.production.min.js"(exports) {
    "use strict";
    function f(a, b) {
      var c = a.length;
      a.push(b);
      a: for (; 0 < c; ) {
        var d = c - 1 >>> 1, e = a[d];
        if (0 < g(e, b)) a[d] = b, a[c] = e, c = d;
        else break a;
      }
    }
    function h(a) {
      return 0 === a.length ? null : a[0];
    }
    function k(a) {
      if (0 === a.length) return null;
      var b = a[0], c = a.pop();
      if (c !== b) {
        a[0] = c;
        a: for (var d = 0, e = a.length, w = e >>> 1; d < w; ) {
          var m = 2 * (d + 1) - 1, C = a[m], n = m + 1, x = a[n];
          if (0 > g(C, c)) n < e && 0 > g(x, C) ? (a[d] = x, a[n] = c, d = n) : (a[d] = C, a[m] = c, d = m);
          else if (n < e && 0 > g(x, c)) a[d] = x, a[n] = c, d = n;
          else break a;
        }
      }
      return b;
    }
    function g(a, b) {
      var c = a.sortIndex - b.sortIndex;
      return 0 !== c ? c : a.id - b.id;
    }
    if ("object" === typeof performance && "function" === typeof performance.now) {
      l = performance;
      exports.unstable_now = function() {
        return l.now();
      };
    } else {
      p = Date, q = p.now();
      exports.unstable_now = function() {
        return p.now() - q;
      };
    }
    var l;
    var p;
    var q;
    var r = [];
    var t = [];
    var u = 1;
    var v = null;
    var y = 3;
    var z = false;
    var A = false;
    var B = false;
    var D = "function" === typeof setTimeout ? setTimeout : null;
    var E = "function" === typeof clearTimeout ? clearTimeout : null;
    var F = "undefined" !== typeof setImmediate ? setImmediate : null;
    "undefined" !== typeof navigator && void 0 !== navigator.scheduling && void 0 !== navigator.scheduling.isInputPending && navigator.scheduling.isInputPending.bind(navigator.scheduling);
    function G(a) {
      for (var b = h(t); null !== b; ) {
        if (null === b.callback) k(t);
        else if (b.startTime <= a) k(t), b.sortIndex = b.expirationTime, f(r, b);
        else break;
        b = h(t);
      }
    }
    function H(a) {
      B = false;
      G(a);
      if (!A) if (null !== h(r)) A = true, I(J);
      else {
        var b = h(t);
        null !== b && K(H, b.startTime - a);
      }
    }
    function J(a, b) {
      A = false;
      B && (B = false, E(L), L = -1);
      z = true;
      var c = y;
      try {
        G(b);
        for (v = h(r); null !== v && (!(v.expirationTime > b) || a && !M()); ) {
          var d = v.callback;
          if ("function" === typeof d) {
            v.callback = null;
            y = v.priorityLevel;
            var e = d(v.expirationTime <= b);
            b = exports.unstable_now();
            "function" === typeof e ? v.callback = e : v === h(r) && k(r);
            G(b);
          } else k(r);
          v = h(r);
        }
        if (null !== v) var w = true;
        else {
          var m = h(t);
          null !== m && K(H, m.startTime - b);
          w = false;
        }
        return w;
      } finally {
        v = null, y = c, z = false;
      }
    }
    var N = false;
    var O = null;
    var L = -1;
    var P = 5;
    var Q = -1;
    function M() {
      return exports.unstable_now() - Q < P ? false : true;
    }
    function R() {
      if (null !== O) {
        var a = exports.unstable_now();
        Q = a;
        var b = true;
        try {
          b = O(true, a);
        } finally {
          b ? S() : (N = false, O = null);
        }
      } else N = false;
    }
    var S;
    if ("function" === typeof F) S = function() {
      F(R);
    };
    else if ("undefined" !== typeof MessageChannel) {
      T = new MessageChannel(), U = T.port2;
      T.port1.onmessage = R;
      S = function() {
        U.postMessage(null);
      };
    } else S = function() {
      D(R, 0);
    };
    var T;
    var U;
    function I(a) {
      O = a;
      N || (N = true, S());
    }
    function K(a, b) {
      L = D(function() {
        a(exports.unstable_now());
      }, b);
    }
    exports.unstable_IdlePriority = 5;
    exports.unstable_ImmediatePriority = 1;
    exports.unstable_LowPriority = 4;
    exports.unstable_NormalPriority = 3;
    exports.unstable_Profiling = null;
    exports.unstable_UserBlockingPriority = 2;
    exports.unstable_cancelCallback = function(a) {
      a.callback = null;
    };
    exports.unstable_continueExecution = function() {
      A || z || (A = true, I(J));
    };
    exports.unstable_forceFrameRate = function(a) {
      0 > a || 125 < a ? console.error("forceFrameRate takes a positive int between 0 and 125, forcing frame rates higher than 125 fps is not supported") : P = 0 < a ? Math.floor(1e3 / a) : 5;
    };
    exports.unstable_getCurrentPriorityLevel = function() {
      return y;
    };
    exports.unstable_getFirstCallbackNode = function() {
      return h(r);
    };
    exports.unstable_next = function(a) {
      switch (y) {
        case 1:
        case 2:
        case 3:
          var b = 3;
          break;
        default:
          b = y;
      }
      var c = y;
      y = b;
      try {
        return a();
      } finally {
        y = c;
      }
    };
    exports.unstable_pauseExecution = function() {
    };
    exports.unstable_requestPaint = function() {
    };
    exports.unstable_runWithPriority = function(a, b) {
      switch (a) {
        case 1:
        case 2:
        case 3:
        case 4:
        case 5:
          break;
        default:
          a = 3;
      }
      var c = y;
      y = a;
      try {
        return b();
      } finally {
        y = c;
      }
    };
    exports.unstable_scheduleCallback = function(a, b, c) {
      var d = exports.unstable_now();
      "object" === typeof c && null !== c ? (c = c.delay, c = "number" === typeof c && 0 < c ? d + c : d) : c = d;
      switch (a) {
        case 1:
          var e = -1;
          break;
        case 2:
          e = 250;
          break;
        case 5:
          e = 1073741823;
          break;
        case 4:
          e = 1e4;
          break;
        default:
          e = 5e3;
      }
      e = c + e;
      a = { id: u++, callback: b, priorityLevel: a, startTime: c, expirationTime: e, sortIndex: -1 };
      c > d ? (a.sortIndex = c, f(t, a), null === h(r) && a === h(t) && (B ? (E(L), L = -1) : B = true, K(H, c - d))) : (a.sortIndex = e, f(r, a), A || z || (A = true, I(J)));
      return a;
    };
    exports.unstable_shouldYield = M;
    exports.unstable_wrapCallback = function(a) {
      var b = y;
      return function() {
        var c = y;
        y = b;
        try {
          return a.apply(this, arguments);
        } finally {
          y = c;
        }
      };
    };
  }
});

// node_modules/scheduler/index.js
var require_scheduler = __commonJS({
  "node_modules/scheduler/index.js"(exports, module) {
    "use strict";
    if (true) {
      module.exports = require_scheduler_production_min();
    } else {
      module.exports = null;
    }
  }
});

// node_modules/react-dom/cjs/react-dom.production.min.js
var require_react_dom_production_min = __commonJS({
  "node_modules/react-dom/cjs/react-dom.production.min.js"(exports) {
    "use strict";
    var aa = require_react();
    var ca = require_scheduler();
    function p(a) {
      for (var b = "https://reactjs.org/docs/error-decoder.html?invariant=" + a, c = 1; c < arguments.length; c++) b += "&args[]=" + encodeURIComponent(arguments[c]);
      return "Minified React error #" + a + "; visit " + b + " for the full message or use the non-minified dev environment for full errors and additional helpful warnings.";
    }
    var da = /* @__PURE__ */ new Set();
    var ea = {};
    function fa(a, b) {
      ha(a, b);
      ha(a + "Capture", b);
    }
    function ha(a, b) {
      ea[a] = b;
      for (a = 0; a < b.length; a++) da.add(b[a]);
    }
    var ia = !("undefined" === typeof window || "undefined" === typeof window.document || "undefined" === typeof window.document.createElement);
    var ja = Object.prototype.hasOwnProperty;
    var ka = /^[:A-Z_a-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF\u200C-\u200D\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD][:A-Z_a-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u02FF\u0370-\u037D\u037F-\u1FFF\u200C-\u200D\u2070-\u218F\u2C00-\u2FEF\u3001-\uD7FF\uF900-\uFDCF\uFDF0-\uFFFD\-.0-9\u00B7\u0300-\u036F\u203F-\u2040]*$/;
    var la = {};
    var ma = {};
    function oa(a) {
      if (ja.call(ma, a)) return true;
      if (ja.call(la, a)) return false;
      if (ka.test(a)) return ma[a] = true;
      la[a] = true;
      return false;
    }
    function pa(a, b, c, d) {
      if (null !== c && 0 === c.type) return false;
      switch (typeof b) {
        case "function":
        case "symbol":
          return true;
        case "boolean":
          if (d) return false;
          if (null !== c) return !c.acceptsBooleans;
          a = a.toLowerCase().slice(0, 5);
          return "data-" !== a && "aria-" !== a;
        default:
          return false;
      }
    }
    function qa(a, b, c, d) {
      if (null === b || "undefined" === typeof b || pa(a, b, c, d)) return true;
      if (d) return false;
      if (null !== c) switch (c.type) {
        case 3:
          return !b;
        case 4:
          return false === b;
        case 5:
          return isNaN(b);
        case 6:
          return isNaN(b) || 1 > b;
      }
      return false;
    }
    function v(a, b, c, d, e, f, g) {
      this.acceptsBooleans = 2 === b || 3 === b || 4 === b;
      this.attributeName = d;
      this.attributeNamespace = e;
      this.mustUseProperty = c;
      this.propertyName = a;
      this.type = b;
      this.sanitizeURL = f;
      this.removeEmptyString = g;
    }
    var z = {};
    "children dangerouslySetInnerHTML defaultValue defaultChecked innerHTML suppressContentEditableWarning suppressHydrationWarning style".split(" ").forEach(function(a) {
      z[a] = new v(a, 0, false, a, null, false, false);
    });
    [["acceptCharset", "accept-charset"], ["className", "class"], ["htmlFor", "for"], ["httpEquiv", "http-equiv"]].forEach(function(a) {
      var b = a[0];
      z[b] = new v(b, 1, false, a[1], null, false, false);
    });
    ["contentEditable", "draggable", "spellCheck", "value"].forEach(function(a) {
      z[a] = new v(a, 2, false, a.toLowerCase(), null, false, false);
    });
    ["autoReverse", "externalResourcesRequired", "focusable", "preserveAlpha"].forEach(function(a) {
      z[a] = new v(a, 2, false, a, null, false, false);
    });
    "allowFullScreen async autoFocus autoPlay controls default defer disabled disablePictureInPicture disableRemotePlayback formNoValidate hidden loop noModule noValidate open playsInline readOnly required reversed scoped seamless itemScope".split(" ").forEach(function(a) {
      z[a] = new v(a, 3, false, a.toLowerCase(), null, false, false);
    });
    ["checked", "multiple", "muted", "selected"].forEach(function(a) {
      z[a] = new v(a, 3, true, a, null, false, false);
    });
    ["capture", "download"].forEach(function(a) {
      z[a] = new v(a, 4, false, a, null, false, false);
    });
    ["cols", "rows", "size", "span"].forEach(function(a) {
      z[a] = new v(a, 6, false, a, null, false, false);
    });
    ["rowSpan", "start"].forEach(function(a) {
      z[a] = new v(a, 5, false, a.toLowerCase(), null, false, false);
    });
    var ra = /[\-:]([a-z])/g;
    function sa(a) {
      return a[1].toUpperCase();
    }
    "accent-height alignment-baseline arabic-form baseline-shift cap-height clip-path clip-rule color-interpolation color-interpolation-filters color-profile color-rendering dominant-baseline enable-background fill-opacity fill-rule flood-color flood-opacity font-family font-size font-size-adjust font-stretch font-style font-variant font-weight glyph-name glyph-orientation-horizontal glyph-orientation-vertical horiz-adv-x horiz-origin-x image-rendering letter-spacing lighting-color marker-end marker-mid marker-start overline-position overline-thickness paint-order panose-1 pointer-events rendering-intent shape-rendering stop-color stop-opacity strikethrough-position strikethrough-thickness stroke-dasharray stroke-dashoffset stroke-linecap stroke-linejoin stroke-miterlimit stroke-opacity stroke-width text-anchor text-decoration text-rendering underline-position underline-thickness unicode-bidi unicode-range units-per-em v-alphabetic v-hanging v-ideographic v-mathematical vector-effect vert-adv-y vert-origin-x vert-origin-y word-spacing writing-mode xmlns:xlink x-height".split(" ").forEach(function(a) {
      var b = a.replace(
        ra,
        sa
      );
      z[b] = new v(b, 1, false, a, null, false, false);
    });
    "xlink:actuate xlink:arcrole xlink:role xlink:show xlink:title xlink:type".split(" ").forEach(function(a) {
      var b = a.replace(ra, sa);
      z[b] = new v(b, 1, false, a, "http://www.w3.org/1999/xlink", false, false);
    });
    ["xml:base", "xml:lang", "xml:space"].forEach(function(a) {
      var b = a.replace(ra, sa);
      z[b] = new v(b, 1, false, a, "http://www.w3.org/XML/1998/namespace", false, false);
    });
    ["tabIndex", "crossOrigin"].forEach(function(a) {
      z[a] = new v(a, 1, false, a.toLowerCase(), null, false, false);
    });
    z.xlinkHref = new v("xlinkHref", 1, false, "xlink:href", "http://www.w3.org/1999/xlink", true, false);
    ["src", "href", "action", "formAction"].forEach(function(a) {
      z[a] = new v(a, 1, false, a.toLowerCase(), null, true, true);
    });
    function ta(a, b, c, d) {
      var e = z.hasOwnProperty(b) ? z[b] : null;
      if (null !== e ? 0 !== e.type : d || !(2 < b.length) || "o" !== b[0] && "O" !== b[0] || "n" !== b[1] && "N" !== b[1]) qa(b, c, e, d) && (c = null), d || null === e ? oa(b) && (null === c ? a.removeAttribute(b) : a.setAttribute(b, "" + c)) : e.mustUseProperty ? a[e.propertyName] = null === c ? 3 === e.type ? false : "" : c : (b = e.attributeName, d = e.attributeNamespace, null === c ? a.removeAttribute(b) : (e = e.type, c = 3 === e || 4 === e && true === c ? "" : "" + c, d ? a.setAttributeNS(d, b, c) : a.setAttribute(b, c)));
    }
    var ua = aa.__SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED;
    var va = Symbol.for("react.element");
    var wa = Symbol.for("react.portal");
    var ya = Symbol.for("react.fragment");
    var za = Symbol.for("react.strict_mode");
    var Aa = Symbol.for("react.profiler");
    var Ba = Symbol.for("react.provider");
    var Ca = Symbol.for("react.context");
    var Da = Symbol.for("react.forward_ref");
    var Ea = Symbol.for("react.suspense");
    var Fa = Symbol.for("react.suspense_list");
    var Ga = Symbol.for("react.memo");
    var Ha = Symbol.for("react.lazy");
    Symbol.for("react.scope");
    Symbol.for("react.debug_trace_mode");
    var Ia = Symbol.for("react.offscreen");
    Symbol.for("react.legacy_hidden");
    Symbol.for("react.cache");
    Symbol.for("react.tracing_marker");
    var Ja = Symbol.iterator;
    function Ka(a) {
      if (null === a || "object" !== typeof a) return null;
      a = Ja && a[Ja] || a["@@iterator"];
      return "function" === typeof a ? a : null;
    }
    var A = Object.assign;
    var La;
    function Ma(a) {
      if (void 0 === La) try {
        throw Error();
      } catch (c) {
        var b = c.stack.trim().match(/\n( *(at )?)/);
        La = b && b[1] || "";
      }
      return "\n" + La + a;
    }
    var Na = false;
    function Oa(a, b) {
      if (!a || Na) return "";
      Na = true;
      var c = Error.prepareStackTrace;
      Error.prepareStackTrace = void 0;
      try {
        if (b) if (b = function() {
          throw Error();
        }, Object.defineProperty(b.prototype, "props", { set: function() {
          throw Error();
        } }), "object" === typeof Reflect && Reflect.construct) {
          try {
            Reflect.construct(b, []);
          } catch (l) {
            var d = l;
          }
          Reflect.construct(a, [], b);
        } else {
          try {
            b.call();
          } catch (l) {
            d = l;
          }
          a.call(b.prototype);
        }
        else {
          try {
            throw Error();
          } catch (l) {
            d = l;
          }
          a();
        }
      } catch (l) {
        if (l && d && "string" === typeof l.stack) {
          for (var e = l.stack.split("\n"), f = d.stack.split("\n"), g = e.length - 1, h = f.length - 1; 1 <= g && 0 <= h && e[g] !== f[h]; ) h--;
          for (; 1 <= g && 0 <= h; g--, h--) if (e[g] !== f[h]) {
            if (1 !== g || 1 !== h) {
              do
                if (g--, h--, 0 > h || e[g] !== f[h]) {
                  var k = "\n" + e[g].replace(" at new ", " at ");
                  a.displayName && k.includes("<anonymous>") && (k = k.replace("<anonymous>", a.displayName));
                  return k;
                }
              while (1 <= g && 0 <= h);
            }
            break;
          }
        }
      } finally {
        Na = false, Error.prepareStackTrace = c;
      }
      return (a = a ? a.displayName || a.name : "") ? Ma(a) : "";
    }
    function Pa(a) {
      switch (a.tag) {
        case 5:
          return Ma(a.type);
        case 16:
          return Ma("Lazy");
        case 13:
          return Ma("Suspense");
        case 19:
          return Ma("SuspenseList");
        case 0:
        case 2:
        case 15:
          return a = Oa(a.type, false), a;
        case 11:
          return a = Oa(a.type.render, false), a;
        case 1:
          return a = Oa(a.type, true), a;
        default:
          return "";
      }
    }
    function Qa(a) {
      if (null == a) return null;
      if ("function" === typeof a) return a.displayName || a.name || null;
      if ("string" === typeof a) return a;
      switch (a) {
        case ya:
          return "Fragment";
        case wa:
          return "Portal";
        case Aa:
          return "Profiler";
        case za:
          return "StrictMode";
        case Ea:
          return "Suspense";
        case Fa:
          return "SuspenseList";
      }
      if ("object" === typeof a) switch (a.$$typeof) {
        case Ca:
          return (a.displayName || "Context") + ".Consumer";
        case Ba:
          return (a._context.displayName || "Context") + ".Provider";
        case Da:
          var b = a.render;
          a = a.displayName;
          a || (a = b.displayName || b.name || "", a = "" !== a ? "ForwardRef(" + a + ")" : "ForwardRef");
          return a;
        case Ga:
          return b = a.displayName || null, null !== b ? b : Qa(a.type) || "Memo";
        case Ha:
          b = a._payload;
          a = a._init;
          try {
            return Qa(a(b));
          } catch (c) {
          }
      }
      return null;
    }
    function Ra(a) {
      var b = a.type;
      switch (a.tag) {
        case 24:
          return "Cache";
        case 9:
          return (b.displayName || "Context") + ".Consumer";
        case 10:
          return (b._context.displayName || "Context") + ".Provider";
        case 18:
          return "DehydratedFragment";
        case 11:
          return a = b.render, a = a.displayName || a.name || "", b.displayName || ("" !== a ? "ForwardRef(" + a + ")" : "ForwardRef");
        case 7:
          return "Fragment";
        case 5:
          return b;
        case 4:
          return "Portal";
        case 3:
          return "Root";
        case 6:
          return "Text";
        case 16:
          return Qa(b);
        case 8:
          return b === za ? "StrictMode" : "Mode";
        case 22:
          return "Offscreen";
        case 12:
          return "Profiler";
        case 21:
          return "Scope";
        case 13:
          return "Suspense";
        case 19:
          return "SuspenseList";
        case 25:
          return "TracingMarker";
        case 1:
        case 0:
        case 17:
        case 2:
        case 14:
        case 15:
          if ("function" === typeof b) return b.displayName || b.name || null;
          if ("string" === typeof b) return b;
      }
      return null;
    }
    function Sa(a) {
      switch (typeof a) {
        case "boolean":
        case "number":
        case "string":
        case "undefined":
          return a;
        case "object":
          return a;
        default:
          return "";
      }
    }
    function Ta(a) {
      var b = a.type;
      return (a = a.nodeName) && "input" === a.toLowerCase() && ("checkbox" === b || "radio" === b);
    }
    function Ua(a) {
      var b = Ta(a) ? "checked" : "value", c = Object.getOwnPropertyDescriptor(a.constructor.prototype, b), d = "" + a[b];
      if (!a.hasOwnProperty(b) && "undefined" !== typeof c && "function" === typeof c.get && "function" === typeof c.set) {
        var e = c.get, f = c.set;
        Object.defineProperty(a, b, { configurable: true, get: function() {
          return e.call(this);
        }, set: function(a2) {
          d = "" + a2;
          f.call(this, a2);
        } });
        Object.defineProperty(a, b, { enumerable: c.enumerable });
        return { getValue: function() {
          return d;
        }, setValue: function(a2) {
          d = "" + a2;
        }, stopTracking: function() {
          a._valueTracker = null;
          delete a[b];
        } };
      }
    }
    function Va(a) {
      a._valueTracker || (a._valueTracker = Ua(a));
    }
    function Wa(a) {
      if (!a) return false;
      var b = a._valueTracker;
      if (!b) return true;
      var c = b.getValue();
      var d = "";
      a && (d = Ta(a) ? a.checked ? "true" : "false" : a.value);
      a = d;
      return a !== c ? (b.setValue(a), true) : false;
    }
    function Xa(a) {
      a = a || ("undefined" !== typeof document ? document : void 0);
      if ("undefined" === typeof a) return null;
      try {
        return a.activeElement || a.body;
      } catch (b) {
        return a.body;
      }
    }
    function Ya(a, b) {
      var c = b.checked;
      return A({}, b, { defaultChecked: void 0, defaultValue: void 0, value: void 0, checked: null != c ? c : a._wrapperState.initialChecked });
    }
    function Za(a, b) {
      var c = null == b.defaultValue ? "" : b.defaultValue, d = null != b.checked ? b.checked : b.defaultChecked;
      c = Sa(null != b.value ? b.value : c);
      a._wrapperState = { initialChecked: d, initialValue: c, controlled: "checkbox" === b.type || "radio" === b.type ? null != b.checked : null != b.value };
    }
    function ab(a, b) {
      b = b.checked;
      null != b && ta(a, "checked", b, false);
    }
    function bb(a, b) {
      ab(a, b);
      var c = Sa(b.value), d = b.type;
      if (null != c) if ("number" === d) {
        if (0 === c && "" === a.value || a.value != c) a.value = "" + c;
      } else a.value !== "" + c && (a.value = "" + c);
      else if ("submit" === d || "reset" === d) {
        a.removeAttribute("value");
        return;
      }
      b.hasOwnProperty("value") ? cb(a, b.type, c) : b.hasOwnProperty("defaultValue") && cb(a, b.type, Sa(b.defaultValue));
      null == b.checked && null != b.defaultChecked && (a.defaultChecked = !!b.defaultChecked);
    }
    function db(a, b, c) {
      if (b.hasOwnProperty("value") || b.hasOwnProperty("defaultValue")) {
        var d = b.type;
        if (!("submit" !== d && "reset" !== d || void 0 !== b.value && null !== b.value)) return;
        b = "" + a._wrapperState.initialValue;
        c || b === a.value || (a.value = b);
        a.defaultValue = b;
      }
      c = a.name;
      "" !== c && (a.name = "");
      a.defaultChecked = !!a._wrapperState.initialChecked;
      "" !== c && (a.name = c);
    }
    function cb(a, b, c) {
      if ("number" !== b || Xa(a.ownerDocument) !== a) null == c ? a.defaultValue = "" + a._wrapperState.initialValue : a.defaultValue !== "" + c && (a.defaultValue = "" + c);
    }
    var eb = Array.isArray;
    function fb(a, b, c, d) {
      a = a.options;
      if (b) {
        b = {};
        for (var e = 0; e < c.length; e++) b["$" + c[e]] = true;
        for (c = 0; c < a.length; c++) e = b.hasOwnProperty("$" + a[c].value), a[c].selected !== e && (a[c].selected = e), e && d && (a[c].defaultSelected = true);
      } else {
        c = "" + Sa(c);
        b = null;
        for (e = 0; e < a.length; e++) {
          if (a[e].value === c) {
            a[e].selected = true;
            d && (a[e].defaultSelected = true);
            return;
          }
          null !== b || a[e].disabled || (b = a[e]);
        }
        null !== b && (b.selected = true);
      }
    }
    function gb(a, b) {
      if (null != b.dangerouslySetInnerHTML) throw Error(p(91));
      return A({}, b, { value: void 0, defaultValue: void 0, children: "" + a._wrapperState.initialValue });
    }
    function hb(a, b) {
      var c = b.value;
      if (null == c) {
        c = b.children;
        b = b.defaultValue;
        if (null != c) {
          if (null != b) throw Error(p(92));
          if (eb(c)) {
            if (1 < c.length) throw Error(p(93));
            c = c[0];
          }
          b = c;
        }
        null == b && (b = "");
        c = b;
      }
      a._wrapperState = { initialValue: Sa(c) };
    }
    function ib(a, b) {
      var c = Sa(b.value), d = Sa(b.defaultValue);
      null != c && (c = "" + c, c !== a.value && (a.value = c), null == b.defaultValue && a.defaultValue !== c && (a.defaultValue = c));
      null != d && (a.defaultValue = "" + d);
    }
    function jb(a) {
      var b = a.textContent;
      b === a._wrapperState.initialValue && "" !== b && null !== b && (a.value = b);
    }
    function kb(a) {
      switch (a) {
        case "svg":
          return "http://www.w3.org/2000/svg";
        case "math":
          return "http://www.w3.org/1998/Math/MathML";
        default:
          return "http://www.w3.org/1999/xhtml";
      }
    }
    function lb(a, b) {
      return null == a || "http://www.w3.org/1999/xhtml" === a ? kb(b) : "http://www.w3.org/2000/svg" === a && "foreignObject" === b ? "http://www.w3.org/1999/xhtml" : a;
    }
    var mb;
    var nb = (function(a) {
      return "undefined" !== typeof MSApp && MSApp.execUnsafeLocalFunction ? function(b, c, d, e) {
        MSApp.execUnsafeLocalFunction(function() {
          return a(b, c, d, e);
        });
      } : a;
    })(function(a, b) {
      if ("http://www.w3.org/2000/svg" !== a.namespaceURI || "innerHTML" in a) a.innerHTML = b;
      else {
        mb = mb || document.createElement("div");
        mb.innerHTML = "<svg>" + b.valueOf().toString() + "</svg>";
        for (b = mb.firstChild; a.firstChild; ) a.removeChild(a.firstChild);
        for (; b.firstChild; ) a.appendChild(b.firstChild);
      }
    });
    function ob(a, b) {
      if (b) {
        var c = a.firstChild;
        if (c && c === a.lastChild && 3 === c.nodeType) {
          c.nodeValue = b;
          return;
        }
      }
      a.textContent = b;
    }
    var pb = {
      animationIterationCount: true,
      aspectRatio: true,
      borderImageOutset: true,
      borderImageSlice: true,
      borderImageWidth: true,
      boxFlex: true,
      boxFlexGroup: true,
      boxOrdinalGroup: true,
      columnCount: true,
      columns: true,
      flex: true,
      flexGrow: true,
      flexPositive: true,
      flexShrink: true,
      flexNegative: true,
      flexOrder: true,
      gridArea: true,
      gridRow: true,
      gridRowEnd: true,
      gridRowSpan: true,
      gridRowStart: true,
      gridColumn: true,
      gridColumnEnd: true,
      gridColumnSpan: true,
      gridColumnStart: true,
      fontWeight: true,
      lineClamp: true,
      lineHeight: true,
      opacity: true,
      order: true,
      orphans: true,
      tabSize: true,
      widows: true,
      zIndex: true,
      zoom: true,
      fillOpacity: true,
      floodOpacity: true,
      stopOpacity: true,
      strokeDasharray: true,
      strokeDashoffset: true,
      strokeMiterlimit: true,
      strokeOpacity: true,
      strokeWidth: true
    };
    var qb = ["Webkit", "ms", "Moz", "O"];
    Object.keys(pb).forEach(function(a) {
      qb.forEach(function(b) {
        b = b + a.charAt(0).toUpperCase() + a.substring(1);
        pb[b] = pb[a];
      });
    });
    function rb(a, b, c) {
      return null == b || "boolean" === typeof b || "" === b ? "" : c || "number" !== typeof b || 0 === b || pb.hasOwnProperty(a) && pb[a] ? ("" + b).trim() : b + "px";
    }
    function sb(a, b) {
      a = a.style;
      for (var c in b) if (b.hasOwnProperty(c)) {
        var d = 0 === c.indexOf("--"), e = rb(c, b[c], d);
        "float" === c && (c = "cssFloat");
        d ? a.setProperty(c, e) : a[c] = e;
      }
    }
    var tb = A({ menuitem: true }, { area: true, base: true, br: true, col: true, embed: true, hr: true, img: true, input: true, keygen: true, link: true, meta: true, param: true, source: true, track: true, wbr: true });
    function ub(a, b) {
      if (b) {
        if (tb[a] && (null != b.children || null != b.dangerouslySetInnerHTML)) throw Error(p(137, a));
        if (null != b.dangerouslySetInnerHTML) {
          if (null != b.children) throw Error(p(60));
          if ("object" !== typeof b.dangerouslySetInnerHTML || !("__html" in b.dangerouslySetInnerHTML)) throw Error(p(61));
        }
        if (null != b.style && "object" !== typeof b.style) throw Error(p(62));
      }
    }
    function vb(a, b) {
      if (-1 === a.indexOf("-")) return "string" === typeof b.is;
      switch (a) {
        case "annotation-xml":
        case "color-profile":
        case "font-face":
        case "font-face-src":
        case "font-face-uri":
        case "font-face-format":
        case "font-face-name":
        case "missing-glyph":
          return false;
        default:
          return true;
      }
    }
    var wb = null;
    function xb(a) {
      a = a.target || a.srcElement || window;
      a.correspondingUseElement && (a = a.correspondingUseElement);
      return 3 === a.nodeType ? a.parentNode : a;
    }
    var yb = null;
    var zb = null;
    var Ab = null;
    function Bb(a) {
      if (a = Cb(a)) {
        if ("function" !== typeof yb) throw Error(p(280));
        var b = a.stateNode;
        b && (b = Db(b), yb(a.stateNode, a.type, b));
      }
    }
    function Eb(a) {
      zb ? Ab ? Ab.push(a) : Ab = [a] : zb = a;
    }
    function Fb() {
      if (zb) {
        var a = zb, b = Ab;
        Ab = zb = null;
        Bb(a);
        if (b) for (a = 0; a < b.length; a++) Bb(b[a]);
      }
    }
    function Gb(a, b) {
      return a(b);
    }
    function Hb() {
    }
    var Ib = false;
    function Jb(a, b, c) {
      if (Ib) return a(b, c);
      Ib = true;
      try {
        return Gb(a, b, c);
      } finally {
        if (Ib = false, null !== zb || null !== Ab) Hb(), Fb();
      }
    }
    function Kb(a, b) {
      var c = a.stateNode;
      if (null === c) return null;
      var d = Db(c);
      if (null === d) return null;
      c = d[b];
      a: switch (b) {
        case "onClick":
        case "onClickCapture":
        case "onDoubleClick":
        case "onDoubleClickCapture":
        case "onMouseDown":
        case "onMouseDownCapture":
        case "onMouseMove":
        case "onMouseMoveCapture":
        case "onMouseUp":
        case "onMouseUpCapture":
        case "onMouseEnter":
          (d = !d.disabled) || (a = a.type, d = !("button" === a || "input" === a || "select" === a || "textarea" === a));
          a = !d;
          break a;
        default:
          a = false;
      }
      if (a) return null;
      if (c && "function" !== typeof c) throw Error(p(231, b, typeof c));
      return c;
    }
    var Lb = false;
    if (ia) try {
      Mb = {};
      Object.defineProperty(Mb, "passive", { get: function() {
        Lb = true;
      } });
      window.addEventListener("test", Mb, Mb);
      window.removeEventListener("test", Mb, Mb);
    } catch (a) {
      Lb = false;
    }
    var Mb;
    function Nb(a, b, c, d, e, f, g, h, k) {
      var l = Array.prototype.slice.call(arguments, 3);
      try {
        b.apply(c, l);
      } catch (m) {
        this.onError(m);
      }
    }
    var Ob = false;
    var Pb = null;
    var Qb = false;
    var Rb = null;
    var Sb = { onError: function(a) {
      Ob = true;
      Pb = a;
    } };
    function Tb(a, b, c, d, e, f, g, h, k) {
      Ob = false;
      Pb = null;
      Nb.apply(Sb, arguments);
    }
    function Ub(a, b, c, d, e, f, g, h, k) {
      Tb.apply(this, arguments);
      if (Ob) {
        if (Ob) {
          var l = Pb;
          Ob = false;
          Pb = null;
        } else throw Error(p(198));
        Qb || (Qb = true, Rb = l);
      }
    }
    function Vb(a) {
      var b = a, c = a;
      if (a.alternate) for (; b.return; ) b = b.return;
      else {
        a = b;
        do
          b = a, 0 !== (b.flags & 4098) && (c = b.return), a = b.return;
        while (a);
      }
      return 3 === b.tag ? c : null;
    }
    function Wb(a) {
      if (13 === a.tag) {
        var b = a.memoizedState;
        null === b && (a = a.alternate, null !== a && (b = a.memoizedState));
        if (null !== b) return b.dehydrated;
      }
      return null;
    }
    function Xb(a) {
      if (Vb(a) !== a) throw Error(p(188));
    }
    function Yb(a) {
      var b = a.alternate;
      if (!b) {
        b = Vb(a);
        if (null === b) throw Error(p(188));
        return b !== a ? null : a;
      }
      for (var c = a, d = b; ; ) {
        var e = c.return;
        if (null === e) break;
        var f = e.alternate;
        if (null === f) {
          d = e.return;
          if (null !== d) {
            c = d;
            continue;
          }
          break;
        }
        if (e.child === f.child) {
          for (f = e.child; f; ) {
            if (f === c) return Xb(e), a;
            if (f === d) return Xb(e), b;
            f = f.sibling;
          }
          throw Error(p(188));
        }
        if (c.return !== d.return) c = e, d = f;
        else {
          for (var g = false, h = e.child; h; ) {
            if (h === c) {
              g = true;
              c = e;
              d = f;
              break;
            }
            if (h === d) {
              g = true;
              d = e;
              c = f;
              break;
            }
            h = h.sibling;
          }
          if (!g) {
            for (h = f.child; h; ) {
              if (h === c) {
                g = true;
                c = f;
                d = e;
                break;
              }
              if (h === d) {
                g = true;
                d = f;
                c = e;
                break;
              }
              h = h.sibling;
            }
            if (!g) throw Error(p(189));
          }
        }
        if (c.alternate !== d) throw Error(p(190));
      }
      if (3 !== c.tag) throw Error(p(188));
      return c.stateNode.current === c ? a : b;
    }
    function Zb(a) {
      a = Yb(a);
      return null !== a ? $b(a) : null;
    }
    function $b(a) {
      if (5 === a.tag || 6 === a.tag) return a;
      for (a = a.child; null !== a; ) {
        var b = $b(a);
        if (null !== b) return b;
        a = a.sibling;
      }
      return null;
    }
    var ac = ca.unstable_scheduleCallback;
    var bc = ca.unstable_cancelCallback;
    var cc = ca.unstable_shouldYield;
    var dc = ca.unstable_requestPaint;
    var B = ca.unstable_now;
    var ec = ca.unstable_getCurrentPriorityLevel;
    var fc = ca.unstable_ImmediatePriority;
    var gc = ca.unstable_UserBlockingPriority;
    var hc = ca.unstable_NormalPriority;
    var ic = ca.unstable_LowPriority;
    var jc = ca.unstable_IdlePriority;
    var kc = null;
    var lc = null;
    function mc(a) {
      if (lc && "function" === typeof lc.onCommitFiberRoot) try {
        lc.onCommitFiberRoot(kc, a, void 0, 128 === (a.current.flags & 128));
      } catch (b) {
      }
    }
    var oc = Math.clz32 ? Math.clz32 : nc;
    var pc = Math.log;
    var qc = Math.LN2;
    function nc(a) {
      a >>>= 0;
      return 0 === a ? 32 : 31 - (pc(a) / qc | 0) | 0;
    }
    var rc = 64;
    var sc = 4194304;
    function tc(a) {
      switch (a & -a) {
        case 1:
          return 1;
        case 2:
          return 2;
        case 4:
          return 4;
        case 8:
          return 8;
        case 16:
          return 16;
        case 32:
          return 32;
        case 64:
        case 128:
        case 256:
        case 512:
        case 1024:
        case 2048:
        case 4096:
        case 8192:
        case 16384:
        case 32768:
        case 65536:
        case 131072:
        case 262144:
        case 524288:
        case 1048576:
        case 2097152:
          return a & 4194240;
        case 4194304:
        case 8388608:
        case 16777216:
        case 33554432:
        case 67108864:
          return a & 130023424;
        case 134217728:
          return 134217728;
        case 268435456:
          return 268435456;
        case 536870912:
          return 536870912;
        case 1073741824:
          return 1073741824;
        default:
          return a;
      }
    }
    function uc(a, b) {
      var c = a.pendingLanes;
      if (0 === c) return 0;
      var d = 0, e = a.suspendedLanes, f = a.pingedLanes, g = c & 268435455;
      if (0 !== g) {
        var h = g & ~e;
        0 !== h ? d = tc(h) : (f &= g, 0 !== f && (d = tc(f)));
      } else g = c & ~e, 0 !== g ? d = tc(g) : 0 !== f && (d = tc(f));
      if (0 === d) return 0;
      if (0 !== b && b !== d && 0 === (b & e) && (e = d & -d, f = b & -b, e >= f || 16 === e && 0 !== (f & 4194240))) return b;
      0 !== (d & 4) && (d |= c & 16);
      b = a.entangledLanes;
      if (0 !== b) for (a = a.entanglements, b &= d; 0 < b; ) c = 31 - oc(b), e = 1 << c, d |= a[c], b &= ~e;
      return d;
    }
    function vc(a, b) {
      switch (a) {
        case 1:
        case 2:
        case 4:
          return b + 250;
        case 8:
        case 16:
        case 32:
        case 64:
        case 128:
        case 256:
        case 512:
        case 1024:
        case 2048:
        case 4096:
        case 8192:
        case 16384:
        case 32768:
        case 65536:
        case 131072:
        case 262144:
        case 524288:
        case 1048576:
        case 2097152:
          return b + 5e3;
        case 4194304:
        case 8388608:
        case 16777216:
        case 33554432:
        case 67108864:
          return -1;
        case 134217728:
        case 268435456:
        case 536870912:
        case 1073741824:
          return -1;
        default:
          return -1;
      }
    }
    function wc(a, b) {
      for (var c = a.suspendedLanes, d = a.pingedLanes, e = a.expirationTimes, f = a.pendingLanes; 0 < f; ) {
        var g = 31 - oc(f), h = 1 << g, k = e[g];
        if (-1 === k) {
          if (0 === (h & c) || 0 !== (h & d)) e[g] = vc(h, b);
        } else k <= b && (a.expiredLanes |= h);
        f &= ~h;
      }
    }
    function xc(a) {
      a = a.pendingLanes & -1073741825;
      return 0 !== a ? a : a & 1073741824 ? 1073741824 : 0;
    }
    function yc() {
      var a = rc;
      rc <<= 1;
      0 === (rc & 4194240) && (rc = 64);
      return a;
    }
    function zc(a) {
      for (var b = [], c = 0; 31 > c; c++) b.push(a);
      return b;
    }
    function Ac(a, b, c) {
      a.pendingLanes |= b;
      536870912 !== b && (a.suspendedLanes = 0, a.pingedLanes = 0);
      a = a.eventTimes;
      b = 31 - oc(b);
      a[b] = c;
    }
    function Bc(a, b) {
      var c = a.pendingLanes & ~b;
      a.pendingLanes = b;
      a.suspendedLanes = 0;
      a.pingedLanes = 0;
      a.expiredLanes &= b;
      a.mutableReadLanes &= b;
      a.entangledLanes &= b;
      b = a.entanglements;
      var d = a.eventTimes;
      for (a = a.expirationTimes; 0 < c; ) {
        var e = 31 - oc(c), f = 1 << e;
        b[e] = 0;
        d[e] = -1;
        a[e] = -1;
        c &= ~f;
      }
    }
    function Cc(a, b) {
      var c = a.entangledLanes |= b;
      for (a = a.entanglements; c; ) {
        var d = 31 - oc(c), e = 1 << d;
        e & b | a[d] & b && (a[d] |= b);
        c &= ~e;
      }
    }
    var C = 0;
    function Dc(a) {
      a &= -a;
      return 1 < a ? 4 < a ? 0 !== (a & 268435455) ? 16 : 536870912 : 4 : 1;
    }
    var Ec;
    var Fc;
    var Gc;
    var Hc;
    var Ic;
    var Jc = false;
    var Kc = [];
    var Lc = null;
    var Mc = null;
    var Nc = null;
    var Oc = /* @__PURE__ */ new Map();
    var Pc = /* @__PURE__ */ new Map();
    var Qc = [];
    var Rc = "mousedown mouseup touchcancel touchend touchstart auxclick dblclick pointercancel pointerdown pointerup dragend dragstart drop compositionend compositionstart keydown keypress keyup input textInput copy cut paste click change contextmenu reset submit".split(" ");
    function Sc(a, b) {
      switch (a) {
        case "focusin":
        case "focusout":
          Lc = null;
          break;
        case "dragenter":
        case "dragleave":
          Mc = null;
          break;
        case "mouseover":
        case "mouseout":
          Nc = null;
          break;
        case "pointerover":
        case "pointerout":
          Oc.delete(b.pointerId);
          break;
        case "gotpointercapture":
        case "lostpointercapture":
          Pc.delete(b.pointerId);
      }
    }
    function Tc(a, b, c, d, e, f) {
      if (null === a || a.nativeEvent !== f) return a = { blockedOn: b, domEventName: c, eventSystemFlags: d, nativeEvent: f, targetContainers: [e] }, null !== b && (b = Cb(b), null !== b && Fc(b)), a;
      a.eventSystemFlags |= d;
      b = a.targetContainers;
      null !== e && -1 === b.indexOf(e) && b.push(e);
      return a;
    }
    function Uc(a, b, c, d, e) {
      switch (b) {
        case "focusin":
          return Lc = Tc(Lc, a, b, c, d, e), true;
        case "dragenter":
          return Mc = Tc(Mc, a, b, c, d, e), true;
        case "mouseover":
          return Nc = Tc(Nc, a, b, c, d, e), true;
        case "pointerover":
          var f = e.pointerId;
          Oc.set(f, Tc(Oc.get(f) || null, a, b, c, d, e));
          return true;
        case "gotpointercapture":
          return f = e.pointerId, Pc.set(f, Tc(Pc.get(f) || null, a, b, c, d, e)), true;
      }
      return false;
    }
    function Vc(a) {
      var b = Wc(a.target);
      if (null !== b) {
        var c = Vb(b);
        if (null !== c) {
          if (b = c.tag, 13 === b) {
            if (b = Wb(c), null !== b) {
              a.blockedOn = b;
              Ic(a.priority, function() {
                Gc(c);
              });
              return;
            }
          } else if (3 === b && c.stateNode.current.memoizedState.isDehydrated) {
            a.blockedOn = 3 === c.tag ? c.stateNode.containerInfo : null;
            return;
          }
        }
      }
      a.blockedOn = null;
    }
    function Xc(a) {
      if (null !== a.blockedOn) return false;
      for (var b = a.targetContainers; 0 < b.length; ) {
        var c = Yc(a.domEventName, a.eventSystemFlags, b[0], a.nativeEvent);
        if (null === c) {
          c = a.nativeEvent;
          var d = new c.constructor(c.type, c);
          wb = d;
          c.target.dispatchEvent(d);
          wb = null;
        } else return b = Cb(c), null !== b && Fc(b), a.blockedOn = c, false;
        b.shift();
      }
      return true;
    }
    function Zc(a, b, c) {
      Xc(a) && c.delete(b);
    }
    function $c() {
      Jc = false;
      null !== Lc && Xc(Lc) && (Lc = null);
      null !== Mc && Xc(Mc) && (Mc = null);
      null !== Nc && Xc(Nc) && (Nc = null);
      Oc.forEach(Zc);
      Pc.forEach(Zc);
    }
    function ad(a, b) {
      a.blockedOn === b && (a.blockedOn = null, Jc || (Jc = true, ca.unstable_scheduleCallback(ca.unstable_NormalPriority, $c)));
    }
    function bd(a) {
      function b(b2) {
        return ad(b2, a);
      }
      if (0 < Kc.length) {
        ad(Kc[0], a);
        for (var c = 1; c < Kc.length; c++) {
          var d = Kc[c];
          d.blockedOn === a && (d.blockedOn = null);
        }
      }
      null !== Lc && ad(Lc, a);
      null !== Mc && ad(Mc, a);
      null !== Nc && ad(Nc, a);
      Oc.forEach(b);
      Pc.forEach(b);
      for (c = 0; c < Qc.length; c++) d = Qc[c], d.blockedOn === a && (d.blockedOn = null);
      for (; 0 < Qc.length && (c = Qc[0], null === c.blockedOn); ) Vc(c), null === c.blockedOn && Qc.shift();
    }
    var cd = ua.ReactCurrentBatchConfig;
    var dd = true;
    function ed(a, b, c, d) {
      var e = C, f = cd.transition;
      cd.transition = null;
      try {
        C = 1, fd(a, b, c, d);
      } finally {
        C = e, cd.transition = f;
      }
    }
    function gd(a, b, c, d) {
      var e = C, f = cd.transition;
      cd.transition = null;
      try {
        C = 4, fd(a, b, c, d);
      } finally {
        C = e, cd.transition = f;
      }
    }
    function fd(a, b, c, d) {
      if (dd) {
        var e = Yc(a, b, c, d);
        if (null === e) hd(a, b, d, id, c), Sc(a, d);
        else if (Uc(e, a, b, c, d)) d.stopPropagation();
        else if (Sc(a, d), b & 4 && -1 < Rc.indexOf(a)) {
          for (; null !== e; ) {
            var f = Cb(e);
            null !== f && Ec(f);
            f = Yc(a, b, c, d);
            null === f && hd(a, b, d, id, c);
            if (f === e) break;
            e = f;
          }
          null !== e && d.stopPropagation();
        } else hd(a, b, d, null, c);
      }
    }
    var id = null;
    function Yc(a, b, c, d) {
      id = null;
      a = xb(d);
      a = Wc(a);
      if (null !== a) if (b = Vb(a), null === b) a = null;
      else if (c = b.tag, 13 === c) {
        a = Wb(b);
        if (null !== a) return a;
        a = null;
      } else if (3 === c) {
        if (b.stateNode.current.memoizedState.isDehydrated) return 3 === b.tag ? b.stateNode.containerInfo : null;
        a = null;
      } else b !== a && (a = null);
      id = a;
      return null;
    }
    function jd(a) {
      switch (a) {
        case "cancel":
        case "click":
        case "close":
        case "contextmenu":
        case "copy":
        case "cut":
        case "auxclick":
        case "dblclick":
        case "dragend":
        case "dragstart":
        case "drop":
        case "focusin":
        case "focusout":
        case "input":
        case "invalid":
        case "keydown":
        case "keypress":
        case "keyup":
        case "mousedown":
        case "mouseup":
        case "paste":
        case "pause":
        case "play":
        case "pointercancel":
        case "pointerdown":
        case "pointerup":
        case "ratechange":
        case "reset":
        case "resize":
        case "seeked":
        case "submit":
        case "touchcancel":
        case "touchend":
        case "touchstart":
        case "volumechange":
        case "change":
        case "selectionchange":
        case "textInput":
        case "compositionstart":
        case "compositionend":
        case "compositionupdate":
        case "beforeblur":
        case "afterblur":
        case "beforeinput":
        case "blur":
        case "fullscreenchange":
        case "focus":
        case "hashchange":
        case "popstate":
        case "select":
        case "selectstart":
          return 1;
        case "drag":
        case "dragenter":
        case "dragexit":
        case "dragleave":
        case "dragover":
        case "mousemove":
        case "mouseout":
        case "mouseover":
        case "pointermove":
        case "pointerout":
        case "pointerover":
        case "scroll":
        case "toggle":
        case "touchmove":
        case "wheel":
        case "mouseenter":
        case "mouseleave":
        case "pointerenter":
        case "pointerleave":
          return 4;
        case "message":
          switch (ec()) {
            case fc:
              return 1;
            case gc:
              return 4;
            case hc:
            case ic:
              return 16;
            case jc:
              return 536870912;
            default:
              return 16;
          }
        default:
          return 16;
      }
    }
    var kd = null;
    var ld = null;
    var md = null;
    function nd() {
      if (md) return md;
      var a, b = ld, c = b.length, d, e = "value" in kd ? kd.value : kd.textContent, f = e.length;
      for (a = 0; a < c && b[a] === e[a]; a++) ;
      var g = c - a;
      for (d = 1; d <= g && b[c - d] === e[f - d]; d++) ;
      return md = e.slice(a, 1 < d ? 1 - d : void 0);
    }
    function od(a) {
      var b = a.keyCode;
      "charCode" in a ? (a = a.charCode, 0 === a && 13 === b && (a = 13)) : a = b;
      10 === a && (a = 13);
      return 32 <= a || 13 === a ? a : 0;
    }
    function pd() {
      return true;
    }
    function qd() {
      return false;
    }
    function rd(a) {
      function b(b2, d, e, f, g) {
        this._reactName = b2;
        this._targetInst = e;
        this.type = d;
        this.nativeEvent = f;
        this.target = g;
        this.currentTarget = null;
        for (var c in a) a.hasOwnProperty(c) && (b2 = a[c], this[c] = b2 ? b2(f) : f[c]);
        this.isDefaultPrevented = (null != f.defaultPrevented ? f.defaultPrevented : false === f.returnValue) ? pd : qd;
        this.isPropagationStopped = qd;
        return this;
      }
      A(b.prototype, { preventDefault: function() {
        this.defaultPrevented = true;
        var a2 = this.nativeEvent;
        a2 && (a2.preventDefault ? a2.preventDefault() : "unknown" !== typeof a2.returnValue && (a2.returnValue = false), this.isDefaultPrevented = pd);
      }, stopPropagation: function() {
        var a2 = this.nativeEvent;
        a2 && (a2.stopPropagation ? a2.stopPropagation() : "unknown" !== typeof a2.cancelBubble && (a2.cancelBubble = true), this.isPropagationStopped = pd);
      }, persist: function() {
      }, isPersistent: pd });
      return b;
    }
    var sd = { eventPhase: 0, bubbles: 0, cancelable: 0, timeStamp: function(a) {
      return a.timeStamp || Date.now();
    }, defaultPrevented: 0, isTrusted: 0 };
    var td = rd(sd);
    var ud = A({}, sd, { view: 0, detail: 0 });
    var vd = rd(ud);
    var wd;
    var xd;
    var yd;
    var Ad = A({}, ud, { screenX: 0, screenY: 0, clientX: 0, clientY: 0, pageX: 0, pageY: 0, ctrlKey: 0, shiftKey: 0, altKey: 0, metaKey: 0, getModifierState: zd, button: 0, buttons: 0, relatedTarget: function(a) {
      return void 0 === a.relatedTarget ? a.fromElement === a.srcElement ? a.toElement : a.fromElement : a.relatedTarget;
    }, movementX: function(a) {
      if ("movementX" in a) return a.movementX;
      a !== yd && (yd && "mousemove" === a.type ? (wd = a.screenX - yd.screenX, xd = a.screenY - yd.screenY) : xd = wd = 0, yd = a);
      return wd;
    }, movementY: function(a) {
      return "movementY" in a ? a.movementY : xd;
    } });
    var Bd = rd(Ad);
    var Cd = A({}, Ad, { dataTransfer: 0 });
    var Dd = rd(Cd);
    var Ed = A({}, ud, { relatedTarget: 0 });
    var Fd = rd(Ed);
    var Gd = A({}, sd, { animationName: 0, elapsedTime: 0, pseudoElement: 0 });
    var Hd = rd(Gd);
    var Id = A({}, sd, { clipboardData: function(a) {
      return "clipboardData" in a ? a.clipboardData : window.clipboardData;
    } });
    var Jd = rd(Id);
    var Kd = A({}, sd, { data: 0 });
    var Ld = rd(Kd);
    var Md = {
      Esc: "Escape",
      Spacebar: " ",
      Left: "ArrowLeft",
      Up: "ArrowUp",
      Right: "ArrowRight",
      Down: "ArrowDown",
      Del: "Delete",
      Win: "OS",
      Menu: "ContextMenu",
      Apps: "ContextMenu",
      Scroll: "ScrollLock",
      MozPrintableKey: "Unidentified"
    };
    var Nd = {
      8: "Backspace",
      9: "Tab",
      12: "Clear",
      13: "Enter",
      16: "Shift",
      17: "Control",
      18: "Alt",
      19: "Pause",
      20: "CapsLock",
      27: "Escape",
      32: " ",
      33: "PageUp",
      34: "PageDown",
      35: "End",
      36: "Home",
      37: "ArrowLeft",
      38: "ArrowUp",
      39: "ArrowRight",
      40: "ArrowDown",
      45: "Insert",
      46: "Delete",
      112: "F1",
      113: "F2",
      114: "F3",
      115: "F4",
      116: "F5",
      117: "F6",
      118: "F7",
      119: "F8",
      120: "F9",
      121: "F10",
      122: "F11",
      123: "F12",
      144: "NumLock",
      145: "ScrollLock",
      224: "Meta"
    };
    var Od = { Alt: "altKey", Control: "ctrlKey", Meta: "metaKey", Shift: "shiftKey" };
    function Pd(a) {
      var b = this.nativeEvent;
      return b.getModifierState ? b.getModifierState(a) : (a = Od[a]) ? !!b[a] : false;
    }
    function zd() {
      return Pd;
    }
    var Qd = A({}, ud, { key: function(a) {
      if (a.key) {
        var b = Md[a.key] || a.key;
        if ("Unidentified" !== b) return b;
      }
      return "keypress" === a.type ? (a = od(a), 13 === a ? "Enter" : String.fromCharCode(a)) : "keydown" === a.type || "keyup" === a.type ? Nd[a.keyCode] || "Unidentified" : "";
    }, code: 0, location: 0, ctrlKey: 0, shiftKey: 0, altKey: 0, metaKey: 0, repeat: 0, locale: 0, getModifierState: zd, charCode: function(a) {
      return "keypress" === a.type ? od(a) : 0;
    }, keyCode: function(a) {
      return "keydown" === a.type || "keyup" === a.type ? a.keyCode : 0;
    }, which: function(a) {
      return "keypress" === a.type ? od(a) : "keydown" === a.type || "keyup" === a.type ? a.keyCode : 0;
    } });
    var Rd = rd(Qd);
    var Sd = A({}, Ad, { pointerId: 0, width: 0, height: 0, pressure: 0, tangentialPressure: 0, tiltX: 0, tiltY: 0, twist: 0, pointerType: 0, isPrimary: 0 });
    var Td = rd(Sd);
    var Ud = A({}, ud, { touches: 0, targetTouches: 0, changedTouches: 0, altKey: 0, metaKey: 0, ctrlKey: 0, shiftKey: 0, getModifierState: zd });
    var Vd = rd(Ud);
    var Wd = A({}, sd, { propertyName: 0, elapsedTime: 0, pseudoElement: 0 });
    var Xd = rd(Wd);
    var Yd = A({}, Ad, {
      deltaX: function(a) {
        return "deltaX" in a ? a.deltaX : "wheelDeltaX" in a ? -a.wheelDeltaX : 0;
      },
      deltaY: function(a) {
        return "deltaY" in a ? a.deltaY : "wheelDeltaY" in a ? -a.wheelDeltaY : "wheelDelta" in a ? -a.wheelDelta : 0;
      },
      deltaZ: 0,
      deltaMode: 0
    });
    var Zd = rd(Yd);
    var $d = [9, 13, 27, 32];
    var ae = ia && "CompositionEvent" in window;
    var be = null;
    ia && "documentMode" in document && (be = document.documentMode);
    var ce = ia && "TextEvent" in window && !be;
    var de = ia && (!ae || be && 8 < be && 11 >= be);
    var ee = String.fromCharCode(32);
    var fe = false;
    function ge(a, b) {
      switch (a) {
        case "keyup":
          return -1 !== $d.indexOf(b.keyCode);
        case "keydown":
          return 229 !== b.keyCode;
        case "keypress":
        case "mousedown":
        case "focusout":
          return true;
        default:
          return false;
      }
    }
    function he(a) {
      a = a.detail;
      return "object" === typeof a && "data" in a ? a.data : null;
    }
    var ie = false;
    function je(a, b) {
      switch (a) {
        case "compositionend":
          return he(b);
        case "keypress":
          if (32 !== b.which) return null;
          fe = true;
          return ee;
        case "textInput":
          return a = b.data, a === ee && fe ? null : a;
        default:
          return null;
      }
    }
    function ke(a, b) {
      if (ie) return "compositionend" === a || !ae && ge(a, b) ? (a = nd(), md = ld = kd = null, ie = false, a) : null;
      switch (a) {
        case "paste":
          return null;
        case "keypress":
          if (!(b.ctrlKey || b.altKey || b.metaKey) || b.ctrlKey && b.altKey) {
            if (b.char && 1 < b.char.length) return b.char;
            if (b.which) return String.fromCharCode(b.which);
          }
          return null;
        case "compositionend":
          return de && "ko" !== b.locale ? null : b.data;
        default:
          return null;
      }
    }
    var le = { color: true, date: true, datetime: true, "datetime-local": true, email: true, month: true, number: true, password: true, range: true, search: true, tel: true, text: true, time: true, url: true, week: true };
    function me(a) {
      var b = a && a.nodeName && a.nodeName.toLowerCase();
      return "input" === b ? !!le[a.type] : "textarea" === b ? true : false;
    }
    function ne(a, b, c, d) {
      Eb(d);
      b = oe(b, "onChange");
      0 < b.length && (c = new td("onChange", "change", null, c, d), a.push({ event: c, listeners: b }));
    }
    var pe = null;
    var qe = null;
    function re(a) {
      se(a, 0);
    }
    function te(a) {
      var b = ue(a);
      if (Wa(b)) return a;
    }
    function ve(a, b) {
      if ("change" === a) return b;
    }
    var we = false;
    if (ia) {
      if (ia) {
        ye = "oninput" in document;
        if (!ye) {
          ze = document.createElement("div");
          ze.setAttribute("oninput", "return;");
          ye = "function" === typeof ze.oninput;
        }
        xe = ye;
      } else xe = false;
      we = xe && (!document.documentMode || 9 < document.documentMode);
    }
    var xe;
    var ye;
    var ze;
    function Ae() {
      pe && (pe.detachEvent("onpropertychange", Be), qe = pe = null);
    }
    function Be(a) {
      if ("value" === a.propertyName && te(qe)) {
        var b = [];
        ne(b, qe, a, xb(a));
        Jb(re, b);
      }
    }
    function Ce(a, b, c) {
      "focusin" === a ? (Ae(), pe = b, qe = c, pe.attachEvent("onpropertychange", Be)) : "focusout" === a && Ae();
    }
    function De(a) {
      if ("selectionchange" === a || "keyup" === a || "keydown" === a) return te(qe);
    }
    function Ee(a, b) {
      if ("click" === a) return te(b);
    }
    function Fe(a, b) {
      if ("input" === a || "change" === a) return te(b);
    }
    function Ge(a, b) {
      return a === b && (0 !== a || 1 / a === 1 / b) || a !== a && b !== b;
    }
    var He = "function" === typeof Object.is ? Object.is : Ge;
    function Ie(a, b) {
      if (He(a, b)) return true;
      if ("object" !== typeof a || null === a || "object" !== typeof b || null === b) return false;
      var c = Object.keys(a), d = Object.keys(b);
      if (c.length !== d.length) return false;
      for (d = 0; d < c.length; d++) {
        var e = c[d];
        if (!ja.call(b, e) || !He(a[e], b[e])) return false;
      }
      return true;
    }
    function Je(a) {
      for (; a && a.firstChild; ) a = a.firstChild;
      return a;
    }
    function Ke(a, b) {
      var c = Je(a);
      a = 0;
      for (var d; c; ) {
        if (3 === c.nodeType) {
          d = a + c.textContent.length;
          if (a <= b && d >= b) return { node: c, offset: b - a };
          a = d;
        }
        a: {
          for (; c; ) {
            if (c.nextSibling) {
              c = c.nextSibling;
              break a;
            }
            c = c.parentNode;
          }
          c = void 0;
        }
        c = Je(c);
      }
    }
    function Le(a, b) {
      return a && b ? a === b ? true : a && 3 === a.nodeType ? false : b && 3 === b.nodeType ? Le(a, b.parentNode) : "contains" in a ? a.contains(b) : a.compareDocumentPosition ? !!(a.compareDocumentPosition(b) & 16) : false : false;
    }
    function Me() {
      for (var a = window, b = Xa(); b instanceof a.HTMLIFrameElement; ) {
        try {
          var c = "string" === typeof b.contentWindow.location.href;
        } catch (d) {
          c = false;
        }
        if (c) a = b.contentWindow;
        else break;
        b = Xa(a.document);
      }
      return b;
    }
    function Ne(a) {
      var b = a && a.nodeName && a.nodeName.toLowerCase();
      return b && ("input" === b && ("text" === a.type || "search" === a.type || "tel" === a.type || "url" === a.type || "password" === a.type) || "textarea" === b || "true" === a.contentEditable);
    }
    function Oe(a) {
      var b = Me(), c = a.focusedElem, d = a.selectionRange;
      if (b !== c && c && c.ownerDocument && Le(c.ownerDocument.documentElement, c)) {
        if (null !== d && Ne(c)) {
          if (b = d.start, a = d.end, void 0 === a && (a = b), "selectionStart" in c) c.selectionStart = b, c.selectionEnd = Math.min(a, c.value.length);
          else if (a = (b = c.ownerDocument || document) && b.defaultView || window, a.getSelection) {
            a = a.getSelection();
            var e = c.textContent.length, f = Math.min(d.start, e);
            d = void 0 === d.end ? f : Math.min(d.end, e);
            !a.extend && f > d && (e = d, d = f, f = e);
            e = Ke(c, f);
            var g = Ke(
              c,
              d
            );
            e && g && (1 !== a.rangeCount || a.anchorNode !== e.node || a.anchorOffset !== e.offset || a.focusNode !== g.node || a.focusOffset !== g.offset) && (b = b.createRange(), b.setStart(e.node, e.offset), a.removeAllRanges(), f > d ? (a.addRange(b), a.extend(g.node, g.offset)) : (b.setEnd(g.node, g.offset), a.addRange(b)));
          }
        }
        b = [];
        for (a = c; a = a.parentNode; ) 1 === a.nodeType && b.push({ element: a, left: a.scrollLeft, top: a.scrollTop });
        "function" === typeof c.focus && c.focus();
        for (c = 0; c < b.length; c++) a = b[c], a.element.scrollLeft = a.left, a.element.scrollTop = a.top;
      }
    }
    var Pe = ia && "documentMode" in document && 11 >= document.documentMode;
    var Qe = null;
    var Re = null;
    var Se = null;
    var Te = false;
    function Ue(a, b, c) {
      var d = c.window === c ? c.document : 9 === c.nodeType ? c : c.ownerDocument;
      Te || null == Qe || Qe !== Xa(d) || (d = Qe, "selectionStart" in d && Ne(d) ? d = { start: d.selectionStart, end: d.selectionEnd } : (d = (d.ownerDocument && d.ownerDocument.defaultView || window).getSelection(), d = { anchorNode: d.anchorNode, anchorOffset: d.anchorOffset, focusNode: d.focusNode, focusOffset: d.focusOffset }), Se && Ie(Se, d) || (Se = d, d = oe(Re, "onSelect"), 0 < d.length && (b = new td("onSelect", "select", null, b, c), a.push({ event: b, listeners: d }), b.target = Qe)));
    }
    function Ve(a, b) {
      var c = {};
      c[a.toLowerCase()] = b.toLowerCase();
      c["Webkit" + a] = "webkit" + b;
      c["Moz" + a] = "moz" + b;
      return c;
    }
    var We = { animationend: Ve("Animation", "AnimationEnd"), animationiteration: Ve("Animation", "AnimationIteration"), animationstart: Ve("Animation", "AnimationStart"), transitionend: Ve("Transition", "TransitionEnd") };
    var Xe = {};
    var Ye = {};
    ia && (Ye = document.createElement("div").style, "AnimationEvent" in window || (delete We.animationend.animation, delete We.animationiteration.animation, delete We.animationstart.animation), "TransitionEvent" in window || delete We.transitionend.transition);
    function Ze(a) {
      if (Xe[a]) return Xe[a];
      if (!We[a]) return a;
      var b = We[a], c;
      for (c in b) if (b.hasOwnProperty(c) && c in Ye) return Xe[a] = b[c];
      return a;
    }
    var $e = Ze("animationend");
    var af = Ze("animationiteration");
    var bf = Ze("animationstart");
    var cf = Ze("transitionend");
    var df = /* @__PURE__ */ new Map();
    var ef = "abort auxClick cancel canPlay canPlayThrough click close contextMenu copy cut drag dragEnd dragEnter dragExit dragLeave dragOver dragStart drop durationChange emptied encrypted ended error gotPointerCapture input invalid keyDown keyPress keyUp load loadedData loadedMetadata loadStart lostPointerCapture mouseDown mouseMove mouseOut mouseOver mouseUp paste pause play playing pointerCancel pointerDown pointerMove pointerOut pointerOver pointerUp progress rateChange reset resize seeked seeking stalled submit suspend timeUpdate touchCancel touchEnd touchStart volumeChange scroll toggle touchMove waiting wheel".split(" ");
    function ff(a, b) {
      df.set(a, b);
      fa(b, [a]);
    }
    for (gf = 0; gf < ef.length; gf++) {
      hf = ef[gf], jf = hf.toLowerCase(), kf = hf[0].toUpperCase() + hf.slice(1);
      ff(jf, "on" + kf);
    }
    var hf;
    var jf;
    var kf;
    var gf;
    ff($e, "onAnimationEnd");
    ff(af, "onAnimationIteration");
    ff(bf, "onAnimationStart");
    ff("dblclick", "onDoubleClick");
    ff("focusin", "onFocus");
    ff("focusout", "onBlur");
    ff(cf, "onTransitionEnd");
    ha("onMouseEnter", ["mouseout", "mouseover"]);
    ha("onMouseLeave", ["mouseout", "mouseover"]);
    ha("onPointerEnter", ["pointerout", "pointerover"]);
    ha("onPointerLeave", ["pointerout", "pointerover"]);
    fa("onChange", "change click focusin focusout input keydown keyup selectionchange".split(" "));
    fa("onSelect", "focusout contextmenu dragend focusin keydown keyup mousedown mouseup selectionchange".split(" "));
    fa("onBeforeInput", ["compositionend", "keypress", "textInput", "paste"]);
    fa("onCompositionEnd", "compositionend focusout keydown keypress keyup mousedown".split(" "));
    fa("onCompositionStart", "compositionstart focusout keydown keypress keyup mousedown".split(" "));
    fa("onCompositionUpdate", "compositionupdate focusout keydown keypress keyup mousedown".split(" "));
    var lf = "abort canplay canplaythrough durationchange emptied encrypted ended error loadeddata loadedmetadata loadstart pause play playing progress ratechange resize seeked seeking stalled suspend timeupdate volumechange waiting".split(" ");
    var mf = new Set("cancel close invalid load scroll toggle".split(" ").concat(lf));
    function nf(a, b, c) {
      var d = a.type || "unknown-event";
      a.currentTarget = c;
      Ub(d, b, void 0, a);
      a.currentTarget = null;
    }
    function se(a, b) {
      b = 0 !== (b & 4);
      for (var c = 0; c < a.length; c++) {
        var d = a[c], e = d.event;
        d = d.listeners;
        a: {
          var f = void 0;
          if (b) for (var g = d.length - 1; 0 <= g; g--) {
            var h = d[g], k = h.instance, l = h.currentTarget;
            h = h.listener;
            if (k !== f && e.isPropagationStopped()) break a;
            nf(e, h, l);
            f = k;
          }
          else for (g = 0; g < d.length; g++) {
            h = d[g];
            k = h.instance;
            l = h.currentTarget;
            h = h.listener;
            if (k !== f && e.isPropagationStopped()) break a;
            nf(e, h, l);
            f = k;
          }
        }
      }
      if (Qb) throw a = Rb, Qb = false, Rb = null, a;
    }
    function D(a, b) {
      var c = b[of];
      void 0 === c && (c = b[of] = /* @__PURE__ */ new Set());
      var d = a + "__bubble";
      c.has(d) || (pf(b, a, 2, false), c.add(d));
    }
    function qf(a, b, c) {
      var d = 0;
      b && (d |= 4);
      pf(c, a, d, b);
    }
    var rf = "_reactListening" + Math.random().toString(36).slice(2);
    function sf(a) {
      if (!a[rf]) {
        a[rf] = true;
        da.forEach(function(b2) {
          "selectionchange" !== b2 && (mf.has(b2) || qf(b2, false, a), qf(b2, true, a));
        });
        var b = 9 === a.nodeType ? a : a.ownerDocument;
        null === b || b[rf] || (b[rf] = true, qf("selectionchange", false, b));
      }
    }
    function pf(a, b, c, d) {
      switch (jd(b)) {
        case 1:
          var e = ed;
          break;
        case 4:
          e = gd;
          break;
        default:
          e = fd;
      }
      c = e.bind(null, b, c, a);
      e = void 0;
      !Lb || "touchstart" !== b && "touchmove" !== b && "wheel" !== b || (e = true);
      d ? void 0 !== e ? a.addEventListener(b, c, { capture: true, passive: e }) : a.addEventListener(b, c, true) : void 0 !== e ? a.addEventListener(b, c, { passive: e }) : a.addEventListener(b, c, false);
    }
    function hd(a, b, c, d, e) {
      var f = d;
      if (0 === (b & 1) && 0 === (b & 2) && null !== d) a: for (; ; ) {
        if (null === d) return;
        var g = d.tag;
        if (3 === g || 4 === g) {
          var h = d.stateNode.containerInfo;
          if (h === e || 8 === h.nodeType && h.parentNode === e) break;
          if (4 === g) for (g = d.return; null !== g; ) {
            var k = g.tag;
            if (3 === k || 4 === k) {
              if (k = g.stateNode.containerInfo, k === e || 8 === k.nodeType && k.parentNode === e) return;
            }
            g = g.return;
          }
          for (; null !== h; ) {
            g = Wc(h);
            if (null === g) return;
            k = g.tag;
            if (5 === k || 6 === k) {
              d = f = g;
              continue a;
            }
            h = h.parentNode;
          }
        }
        d = d.return;
      }
      Jb(function() {
        var d2 = f, e2 = xb(c), g2 = [];
        a: {
          var h2 = df.get(a);
          if (void 0 !== h2) {
            var k2 = td, n = a;
            switch (a) {
              case "keypress":
                if (0 === od(c)) break a;
              case "keydown":
              case "keyup":
                k2 = Rd;
                break;
              case "focusin":
                n = "focus";
                k2 = Fd;
                break;
              case "focusout":
                n = "blur";
                k2 = Fd;
                break;
              case "beforeblur":
              case "afterblur":
                k2 = Fd;
                break;
              case "click":
                if (2 === c.button) break a;
              case "auxclick":
              case "dblclick":
              case "mousedown":
              case "mousemove":
              case "mouseup":
              case "mouseout":
              case "mouseover":
              case "contextmenu":
                k2 = Bd;
                break;
              case "drag":
              case "dragend":
              case "dragenter":
              case "dragexit":
              case "dragleave":
              case "dragover":
              case "dragstart":
              case "drop":
                k2 = Dd;
                break;
              case "touchcancel":
              case "touchend":
              case "touchmove":
              case "touchstart":
                k2 = Vd;
                break;
              case $e:
              case af:
              case bf:
                k2 = Hd;
                break;
              case cf:
                k2 = Xd;
                break;
              case "scroll":
                k2 = vd;
                break;
              case "wheel":
                k2 = Zd;
                break;
              case "copy":
              case "cut":
              case "paste":
                k2 = Jd;
                break;
              case "gotpointercapture":
              case "lostpointercapture":
              case "pointercancel":
              case "pointerdown":
              case "pointermove":
              case "pointerout":
              case "pointerover":
              case "pointerup":
                k2 = Td;
            }
            var t = 0 !== (b & 4), J = !t && "scroll" === a, x = t ? null !== h2 ? h2 + "Capture" : null : h2;
            t = [];
            for (var w = d2, u; null !== w; ) {
              u = w;
              var F = u.stateNode;
              5 === u.tag && null !== F && (u = F, null !== x && (F = Kb(w, x), null != F && t.push(tf(w, F, u))));
              if (J) break;
              w = w.return;
            }
            0 < t.length && (h2 = new k2(h2, n, null, c, e2), g2.push({ event: h2, listeners: t }));
          }
        }
        if (0 === (b & 7)) {
          a: {
            h2 = "mouseover" === a || "pointerover" === a;
            k2 = "mouseout" === a || "pointerout" === a;
            if (h2 && c !== wb && (n = c.relatedTarget || c.fromElement) && (Wc(n) || n[uf])) break a;
            if (k2 || h2) {
              h2 = e2.window === e2 ? e2 : (h2 = e2.ownerDocument) ? h2.defaultView || h2.parentWindow : window;
              if (k2) {
                if (n = c.relatedTarget || c.toElement, k2 = d2, n = n ? Wc(n) : null, null !== n && (J = Vb(n), n !== J || 5 !== n.tag && 6 !== n.tag)) n = null;
              } else k2 = null, n = d2;
              if (k2 !== n) {
                t = Bd;
                F = "onMouseLeave";
                x = "onMouseEnter";
                w = "mouse";
                if ("pointerout" === a || "pointerover" === a) t = Td, F = "onPointerLeave", x = "onPointerEnter", w = "pointer";
                J = null == k2 ? h2 : ue(k2);
                u = null == n ? h2 : ue(n);
                h2 = new t(F, w + "leave", k2, c, e2);
                h2.target = J;
                h2.relatedTarget = u;
                F = null;
                Wc(e2) === d2 && (t = new t(x, w + "enter", n, c, e2), t.target = u, t.relatedTarget = J, F = t);
                J = F;
                if (k2 && n) b: {
                  t = k2;
                  x = n;
                  w = 0;
                  for (u = t; u; u = vf(u)) w++;
                  u = 0;
                  for (F = x; F; F = vf(F)) u++;
                  for (; 0 < w - u; ) t = vf(t), w--;
                  for (; 0 < u - w; ) x = vf(x), u--;
                  for (; w--; ) {
                    if (t === x || null !== x && t === x.alternate) break b;
                    t = vf(t);
                    x = vf(x);
                  }
                  t = null;
                }
                else t = null;
                null !== k2 && wf(g2, h2, k2, t, false);
                null !== n && null !== J && wf(g2, J, n, t, true);
              }
            }
          }
          a: {
            h2 = d2 ? ue(d2) : window;
            k2 = h2.nodeName && h2.nodeName.toLowerCase();
            if ("select" === k2 || "input" === k2 && "file" === h2.type) var na = ve;
            else if (me(h2)) if (we) na = Fe;
            else {
              na = De;
              var xa = Ce;
            }
            else (k2 = h2.nodeName) && "input" === k2.toLowerCase() && ("checkbox" === h2.type || "radio" === h2.type) && (na = Ee);
            if (na && (na = na(a, d2))) {
              ne(g2, na, c, e2);
              break a;
            }
            xa && xa(a, h2, d2);
            "focusout" === a && (xa = h2._wrapperState) && xa.controlled && "number" === h2.type && cb(h2, "number", h2.value);
          }
          xa = d2 ? ue(d2) : window;
          switch (a) {
            case "focusin":
              if (me(xa) || "true" === xa.contentEditable) Qe = xa, Re = d2, Se = null;
              break;
            case "focusout":
              Se = Re = Qe = null;
              break;
            case "mousedown":
              Te = true;
              break;
            case "contextmenu":
            case "mouseup":
            case "dragend":
              Te = false;
              Ue(g2, c, e2);
              break;
            case "selectionchange":
              if (Pe) break;
            case "keydown":
            case "keyup":
              Ue(g2, c, e2);
          }
          var $a;
          if (ae) b: {
            switch (a) {
              case "compositionstart":
                var ba = "onCompositionStart";
                break b;
              case "compositionend":
                ba = "onCompositionEnd";
                break b;
              case "compositionupdate":
                ba = "onCompositionUpdate";
                break b;
            }
            ba = void 0;
          }
          else ie ? ge(a, c) && (ba = "onCompositionEnd") : "keydown" === a && 229 === c.keyCode && (ba = "onCompositionStart");
          ba && (de && "ko" !== c.locale && (ie || "onCompositionStart" !== ba ? "onCompositionEnd" === ba && ie && ($a = nd()) : (kd = e2, ld = "value" in kd ? kd.value : kd.textContent, ie = true)), xa = oe(d2, ba), 0 < xa.length && (ba = new Ld(ba, a, null, c, e2), g2.push({ event: ba, listeners: xa }), $a ? ba.data = $a : ($a = he(c), null !== $a && (ba.data = $a))));
          if ($a = ce ? je(a, c) : ke(a, c)) d2 = oe(d2, "onBeforeInput"), 0 < d2.length && (e2 = new Ld("onBeforeInput", "beforeinput", null, c, e2), g2.push({ event: e2, listeners: d2 }), e2.data = $a);
        }
        se(g2, b);
      });
    }
    function tf(a, b, c) {
      return { instance: a, listener: b, currentTarget: c };
    }
    function oe(a, b) {
      for (var c = b + "Capture", d = []; null !== a; ) {
        var e = a, f = e.stateNode;
        5 === e.tag && null !== f && (e = f, f = Kb(a, c), null != f && d.unshift(tf(a, f, e)), f = Kb(a, b), null != f && d.push(tf(a, f, e)));
        a = a.return;
      }
      return d;
    }
    function vf(a) {
      if (null === a) return null;
      do
        a = a.return;
      while (a && 5 !== a.tag);
      return a ? a : null;
    }
    function wf(a, b, c, d, e) {
      for (var f = b._reactName, g = []; null !== c && c !== d; ) {
        var h = c, k = h.alternate, l = h.stateNode;
        if (null !== k && k === d) break;
        5 === h.tag && null !== l && (h = l, e ? (k = Kb(c, f), null != k && g.unshift(tf(c, k, h))) : e || (k = Kb(c, f), null != k && g.push(tf(c, k, h))));
        c = c.return;
      }
      0 !== g.length && a.push({ event: b, listeners: g });
    }
    var xf = /\r\n?/g;
    var yf = /\u0000|\uFFFD/g;
    function zf(a) {
      return ("string" === typeof a ? a : "" + a).replace(xf, "\n").replace(yf, "");
    }
    function Af(a, b, c) {
      b = zf(b);
      if (zf(a) !== b && c) throw Error(p(425));
    }
    function Bf() {
    }
    var Cf = null;
    var Df = null;
    function Ef(a, b) {
      return "textarea" === a || "noscript" === a || "string" === typeof b.children || "number" === typeof b.children || "object" === typeof b.dangerouslySetInnerHTML && null !== b.dangerouslySetInnerHTML && null != b.dangerouslySetInnerHTML.__html;
    }
    var Ff = "function" === typeof setTimeout ? setTimeout : void 0;
    var Gf = "function" === typeof clearTimeout ? clearTimeout : void 0;
    var Hf = "function" === typeof Promise ? Promise : void 0;
    var Jf = "function" === typeof queueMicrotask ? queueMicrotask : "undefined" !== typeof Hf ? function(a) {
      return Hf.resolve(null).then(a).catch(If);
    } : Ff;
    function If(a) {
      setTimeout(function() {
        throw a;
      });
    }
    function Kf(a, b) {
      var c = b, d = 0;
      do {
        var e = c.nextSibling;
        a.removeChild(c);
        if (e && 8 === e.nodeType) if (c = e.data, "/$" === c) {
          if (0 === d) {
            a.removeChild(e);
            bd(b);
            return;
          }
          d--;
        } else "$" !== c && "$?" !== c && "$!" !== c || d++;
        c = e;
      } while (c);
      bd(b);
    }
    function Lf(a) {
      for (; null != a; a = a.nextSibling) {
        var b = a.nodeType;
        if (1 === b || 3 === b) break;
        if (8 === b) {
          b = a.data;
          if ("$" === b || "$!" === b || "$?" === b) break;
          if ("/$" === b) return null;
        }
      }
      return a;
    }
    function Mf(a) {
      a = a.previousSibling;
      for (var b = 0; a; ) {
        if (8 === a.nodeType) {
          var c = a.data;
          if ("$" === c || "$!" === c || "$?" === c) {
            if (0 === b) return a;
            b--;
          } else "/$" === c && b++;
        }
        a = a.previousSibling;
      }
      return null;
    }
    var Nf = Math.random().toString(36).slice(2);
    var Of = "__reactFiber$" + Nf;
    var Pf = "__reactProps$" + Nf;
    var uf = "__reactContainer$" + Nf;
    var of = "__reactEvents$" + Nf;
    var Qf = "__reactListeners$" + Nf;
    var Rf = "__reactHandles$" + Nf;
    function Wc(a) {
      var b = a[Of];
      if (b) return b;
      for (var c = a.parentNode; c; ) {
        if (b = c[uf] || c[Of]) {
          c = b.alternate;
          if (null !== b.child || null !== c && null !== c.child) for (a = Mf(a); null !== a; ) {
            if (c = a[Of]) return c;
            a = Mf(a);
          }
          return b;
        }
        a = c;
        c = a.parentNode;
      }
      return null;
    }
    function Cb(a) {
      a = a[Of] || a[uf];
      return !a || 5 !== a.tag && 6 !== a.tag && 13 !== a.tag && 3 !== a.tag ? null : a;
    }
    function ue(a) {
      if (5 === a.tag || 6 === a.tag) return a.stateNode;
      throw Error(p(33));
    }
    function Db(a) {
      return a[Pf] || null;
    }
    var Sf = [];
    var Tf = -1;
    function Uf(a) {
      return { current: a };
    }
    function E(a) {
      0 > Tf || (a.current = Sf[Tf], Sf[Tf] = null, Tf--);
    }
    function G(a, b) {
      Tf++;
      Sf[Tf] = a.current;
      a.current = b;
    }
    var Vf = {};
    var H = Uf(Vf);
    var Wf = Uf(false);
    var Xf = Vf;
    function Yf(a, b) {
      var c = a.type.contextTypes;
      if (!c) return Vf;
      var d = a.stateNode;
      if (d && d.__reactInternalMemoizedUnmaskedChildContext === b) return d.__reactInternalMemoizedMaskedChildContext;
      var e = {}, f;
      for (f in c) e[f] = b[f];
      d && (a = a.stateNode, a.__reactInternalMemoizedUnmaskedChildContext = b, a.__reactInternalMemoizedMaskedChildContext = e);
      return e;
    }
    function Zf(a) {
      a = a.childContextTypes;
      return null !== a && void 0 !== a;
    }
    function $f() {
      E(Wf);
      E(H);
    }
    function ag(a, b, c) {
      if (H.current !== Vf) throw Error(p(168));
      G(H, b);
      G(Wf, c);
    }
    function bg(a, b, c) {
      var d = a.stateNode;
      b = b.childContextTypes;
      if ("function" !== typeof d.getChildContext) return c;
      d = d.getChildContext();
      for (var e in d) if (!(e in b)) throw Error(p(108, Ra(a) || "Unknown", e));
      return A({}, c, d);
    }
    function cg(a) {
      a = (a = a.stateNode) && a.__reactInternalMemoizedMergedChildContext || Vf;
      Xf = H.current;
      G(H, a);
      G(Wf, Wf.current);
      return true;
    }
    function dg(a, b, c) {
      var d = a.stateNode;
      if (!d) throw Error(p(169));
      c ? (a = bg(a, b, Xf), d.__reactInternalMemoizedMergedChildContext = a, E(Wf), E(H), G(H, a)) : E(Wf);
      G(Wf, c);
    }
    var eg = null;
    var fg = false;
    var gg = false;
    function hg(a) {
      null === eg ? eg = [a] : eg.push(a);
    }
    function ig(a) {
      fg = true;
      hg(a);
    }
    function jg() {
      if (!gg && null !== eg) {
        gg = true;
        var a = 0, b = C;
        try {
          var c = eg;
          for (C = 1; a < c.length; a++) {
            var d = c[a];
            do
              d = d(true);
            while (null !== d);
          }
          eg = null;
          fg = false;
        } catch (e) {
          throw null !== eg && (eg = eg.slice(a + 1)), ac(fc, jg), e;
        } finally {
          C = b, gg = false;
        }
      }
      return null;
    }
    var kg = [];
    var lg = 0;
    var mg = null;
    var ng = 0;
    var og = [];
    var pg = 0;
    var qg = null;
    var rg = 1;
    var sg = "";
    function tg(a, b) {
      kg[lg++] = ng;
      kg[lg++] = mg;
      mg = a;
      ng = b;
    }
    function ug(a, b, c) {
      og[pg++] = rg;
      og[pg++] = sg;
      og[pg++] = qg;
      qg = a;
      var d = rg;
      a = sg;
      var e = 32 - oc(d) - 1;
      d &= ~(1 << e);
      c += 1;
      var f = 32 - oc(b) + e;
      if (30 < f) {
        var g = e - e % 5;
        f = (d & (1 << g) - 1).toString(32);
        d >>= g;
        e -= g;
        rg = 1 << 32 - oc(b) + e | c << e | d;
        sg = f + a;
      } else rg = 1 << f | c << e | d, sg = a;
    }
    function vg(a) {
      null !== a.return && (tg(a, 1), ug(a, 1, 0));
    }
    function wg(a) {
      for (; a === mg; ) mg = kg[--lg], kg[lg] = null, ng = kg[--lg], kg[lg] = null;
      for (; a === qg; ) qg = og[--pg], og[pg] = null, sg = og[--pg], og[pg] = null, rg = og[--pg], og[pg] = null;
    }
    var xg = null;
    var yg = null;
    var I = false;
    var zg = null;
    function Ag(a, b) {
      var c = Bg(5, null, null, 0);
      c.elementType = "DELETED";
      c.stateNode = b;
      c.return = a;
      b = a.deletions;
      null === b ? (a.deletions = [c], a.flags |= 16) : b.push(c);
    }
    function Cg(a, b) {
      switch (a.tag) {
        case 5:
          var c = a.type;
          b = 1 !== b.nodeType || c.toLowerCase() !== b.nodeName.toLowerCase() ? null : b;
          return null !== b ? (a.stateNode = b, xg = a, yg = Lf(b.firstChild), true) : false;
        case 6:
          return b = "" === a.pendingProps || 3 !== b.nodeType ? null : b, null !== b ? (a.stateNode = b, xg = a, yg = null, true) : false;
        case 13:
          return b = 8 !== b.nodeType ? null : b, null !== b ? (c = null !== qg ? { id: rg, overflow: sg } : null, a.memoizedState = { dehydrated: b, treeContext: c, retryLane: 1073741824 }, c = Bg(18, null, null, 0), c.stateNode = b, c.return = a, a.child = c, xg = a, yg = null, true) : false;
        default:
          return false;
      }
    }
    function Dg(a) {
      return 0 !== (a.mode & 1) && 0 === (a.flags & 128);
    }
    function Eg(a) {
      if (I) {
        var b = yg;
        if (b) {
          var c = b;
          if (!Cg(a, b)) {
            if (Dg(a)) throw Error(p(418));
            b = Lf(c.nextSibling);
            var d = xg;
            b && Cg(a, b) ? Ag(d, c) : (a.flags = a.flags & -4097 | 2, I = false, xg = a);
          }
        } else {
          if (Dg(a)) throw Error(p(418));
          a.flags = a.flags & -4097 | 2;
          I = false;
          xg = a;
        }
      }
    }
    function Fg(a) {
      for (a = a.return; null !== a && 5 !== a.tag && 3 !== a.tag && 13 !== a.tag; ) a = a.return;
      xg = a;
    }
    function Gg(a) {
      if (a !== xg) return false;
      if (!I) return Fg(a), I = true, false;
      var b;
      (b = 3 !== a.tag) && !(b = 5 !== a.tag) && (b = a.type, b = "head" !== b && "body" !== b && !Ef(a.type, a.memoizedProps));
      if (b && (b = yg)) {
        if (Dg(a)) throw Hg(), Error(p(418));
        for (; b; ) Ag(a, b), b = Lf(b.nextSibling);
      }
      Fg(a);
      if (13 === a.tag) {
        a = a.memoizedState;
        a = null !== a ? a.dehydrated : null;
        if (!a) throw Error(p(317));
        a: {
          a = a.nextSibling;
          for (b = 0; a; ) {
            if (8 === a.nodeType) {
              var c = a.data;
              if ("/$" === c) {
                if (0 === b) {
                  yg = Lf(a.nextSibling);
                  break a;
                }
                b--;
              } else "$" !== c && "$!" !== c && "$?" !== c || b++;
            }
            a = a.nextSibling;
          }
          yg = null;
        }
      } else yg = xg ? Lf(a.stateNode.nextSibling) : null;
      return true;
    }
    function Hg() {
      for (var a = yg; a; ) a = Lf(a.nextSibling);
    }
    function Ig() {
      yg = xg = null;
      I = false;
    }
    function Jg(a) {
      null === zg ? zg = [a] : zg.push(a);
    }
    var Kg = ua.ReactCurrentBatchConfig;
    function Lg(a, b, c) {
      a = c.ref;
      if (null !== a && "function" !== typeof a && "object" !== typeof a) {
        if (c._owner) {
          c = c._owner;
          if (c) {
            if (1 !== c.tag) throw Error(p(309));
            var d = c.stateNode;
          }
          if (!d) throw Error(p(147, a));
          var e = d, f = "" + a;
          if (null !== b && null !== b.ref && "function" === typeof b.ref && b.ref._stringRef === f) return b.ref;
          b = function(a2) {
            var b2 = e.refs;
            null === a2 ? delete b2[f] : b2[f] = a2;
          };
          b._stringRef = f;
          return b;
        }
        if ("string" !== typeof a) throw Error(p(284));
        if (!c._owner) throw Error(p(290, a));
      }
      return a;
    }
    function Mg(a, b) {
      a = Object.prototype.toString.call(b);
      throw Error(p(31, "[object Object]" === a ? "object with keys {" + Object.keys(b).join(", ") + "}" : a));
    }
    function Ng(a) {
      var b = a._init;
      return b(a._payload);
    }
    function Og(a) {
      function b(b2, c2) {
        if (a) {
          var d2 = b2.deletions;
          null === d2 ? (b2.deletions = [c2], b2.flags |= 16) : d2.push(c2);
        }
      }
      function c(c2, d2) {
        if (!a) return null;
        for (; null !== d2; ) b(c2, d2), d2 = d2.sibling;
        return null;
      }
      function d(a2, b2) {
        for (a2 = /* @__PURE__ */ new Map(); null !== b2; ) null !== b2.key ? a2.set(b2.key, b2) : a2.set(b2.index, b2), b2 = b2.sibling;
        return a2;
      }
      function e(a2, b2) {
        a2 = Pg(a2, b2);
        a2.index = 0;
        a2.sibling = null;
        return a2;
      }
      function f(b2, c2, d2) {
        b2.index = d2;
        if (!a) return b2.flags |= 1048576, c2;
        d2 = b2.alternate;
        if (null !== d2) return d2 = d2.index, d2 < c2 ? (b2.flags |= 2, c2) : d2;
        b2.flags |= 2;
        return c2;
      }
      function g(b2) {
        a && null === b2.alternate && (b2.flags |= 2);
        return b2;
      }
      function h(a2, b2, c2, d2) {
        if (null === b2 || 6 !== b2.tag) return b2 = Qg(c2, a2.mode, d2), b2.return = a2, b2;
        b2 = e(b2, c2);
        b2.return = a2;
        return b2;
      }
      function k(a2, b2, c2, d2) {
        var f2 = c2.type;
        if (f2 === ya) return m(a2, b2, c2.props.children, d2, c2.key);
        if (null !== b2 && (b2.elementType === f2 || "object" === typeof f2 && null !== f2 && f2.$$typeof === Ha && Ng(f2) === b2.type)) return d2 = e(b2, c2.props), d2.ref = Lg(a2, b2, c2), d2.return = a2, d2;
        d2 = Rg(c2.type, c2.key, c2.props, null, a2.mode, d2);
        d2.ref = Lg(a2, b2, c2);
        d2.return = a2;
        return d2;
      }
      function l(a2, b2, c2, d2) {
        if (null === b2 || 4 !== b2.tag || b2.stateNode.containerInfo !== c2.containerInfo || b2.stateNode.implementation !== c2.implementation) return b2 = Sg(c2, a2.mode, d2), b2.return = a2, b2;
        b2 = e(b2, c2.children || []);
        b2.return = a2;
        return b2;
      }
      function m(a2, b2, c2, d2, f2) {
        if (null === b2 || 7 !== b2.tag) return b2 = Tg(c2, a2.mode, d2, f2), b2.return = a2, b2;
        b2 = e(b2, c2);
        b2.return = a2;
        return b2;
      }
      function q(a2, b2, c2) {
        if ("string" === typeof b2 && "" !== b2 || "number" === typeof b2) return b2 = Qg("" + b2, a2.mode, c2), b2.return = a2, b2;
        if ("object" === typeof b2 && null !== b2) {
          switch (b2.$$typeof) {
            case va:
              return c2 = Rg(b2.type, b2.key, b2.props, null, a2.mode, c2), c2.ref = Lg(a2, null, b2), c2.return = a2, c2;
            case wa:
              return b2 = Sg(b2, a2.mode, c2), b2.return = a2, b2;
            case Ha:
              var d2 = b2._init;
              return q(a2, d2(b2._payload), c2);
          }
          if (eb(b2) || Ka(b2)) return b2 = Tg(b2, a2.mode, c2, null), b2.return = a2, b2;
          Mg(a2, b2);
        }
        return null;
      }
      function r(a2, b2, c2, d2) {
        var e2 = null !== b2 ? b2.key : null;
        if ("string" === typeof c2 && "" !== c2 || "number" === typeof c2) return null !== e2 ? null : h(a2, b2, "" + c2, d2);
        if ("object" === typeof c2 && null !== c2) {
          switch (c2.$$typeof) {
            case va:
              return c2.key === e2 ? k(a2, b2, c2, d2) : null;
            case wa:
              return c2.key === e2 ? l(a2, b2, c2, d2) : null;
            case Ha:
              return e2 = c2._init, r(
                a2,
                b2,
                e2(c2._payload),
                d2
              );
          }
          if (eb(c2) || Ka(c2)) return null !== e2 ? null : m(a2, b2, c2, d2, null);
          Mg(a2, c2);
        }
        return null;
      }
      function y(a2, b2, c2, d2, e2) {
        if ("string" === typeof d2 && "" !== d2 || "number" === typeof d2) return a2 = a2.get(c2) || null, h(b2, a2, "" + d2, e2);
        if ("object" === typeof d2 && null !== d2) {
          switch (d2.$$typeof) {
            case va:
              return a2 = a2.get(null === d2.key ? c2 : d2.key) || null, k(b2, a2, d2, e2);
            case wa:
              return a2 = a2.get(null === d2.key ? c2 : d2.key) || null, l(b2, a2, d2, e2);
            case Ha:
              var f2 = d2._init;
              return y(a2, b2, c2, f2(d2._payload), e2);
          }
          if (eb(d2) || Ka(d2)) return a2 = a2.get(c2) || null, m(b2, a2, d2, e2, null);
          Mg(b2, d2);
        }
        return null;
      }
      function n(e2, g2, h2, k2) {
        for (var l2 = null, m2 = null, u = g2, w = g2 = 0, x = null; null !== u && w < h2.length; w++) {
          u.index > w ? (x = u, u = null) : x = u.sibling;
          var n2 = r(e2, u, h2[w], k2);
          if (null === n2) {
            null === u && (u = x);
            break;
          }
          a && u && null === n2.alternate && b(e2, u);
          g2 = f(n2, g2, w);
          null === m2 ? l2 = n2 : m2.sibling = n2;
          m2 = n2;
          u = x;
        }
        if (w === h2.length) return c(e2, u), I && tg(e2, w), l2;
        if (null === u) {
          for (; w < h2.length; w++) u = q(e2, h2[w], k2), null !== u && (g2 = f(u, g2, w), null === m2 ? l2 = u : m2.sibling = u, m2 = u);
          I && tg(e2, w);
          return l2;
        }
        for (u = d(e2, u); w < h2.length; w++) x = y(u, e2, w, h2[w], k2), null !== x && (a && null !== x.alternate && u.delete(null === x.key ? w : x.key), g2 = f(x, g2, w), null === m2 ? l2 = x : m2.sibling = x, m2 = x);
        a && u.forEach(function(a2) {
          return b(e2, a2);
        });
        I && tg(e2, w);
        return l2;
      }
      function t(e2, g2, h2, k2) {
        var l2 = Ka(h2);
        if ("function" !== typeof l2) throw Error(p(150));
        h2 = l2.call(h2);
        if (null == h2) throw Error(p(151));
        for (var u = l2 = null, m2 = g2, w = g2 = 0, x = null, n2 = h2.next(); null !== m2 && !n2.done; w++, n2 = h2.next()) {
          m2.index > w ? (x = m2, m2 = null) : x = m2.sibling;
          var t2 = r(e2, m2, n2.value, k2);
          if (null === t2) {
            null === m2 && (m2 = x);
            break;
          }
          a && m2 && null === t2.alternate && b(e2, m2);
          g2 = f(t2, g2, w);
          null === u ? l2 = t2 : u.sibling = t2;
          u = t2;
          m2 = x;
        }
        if (n2.done) return c(
          e2,
          m2
        ), I && tg(e2, w), l2;
        if (null === m2) {
          for (; !n2.done; w++, n2 = h2.next()) n2 = q(e2, n2.value, k2), null !== n2 && (g2 = f(n2, g2, w), null === u ? l2 = n2 : u.sibling = n2, u = n2);
          I && tg(e2, w);
          return l2;
        }
        for (m2 = d(e2, m2); !n2.done; w++, n2 = h2.next()) n2 = y(m2, e2, w, n2.value, k2), null !== n2 && (a && null !== n2.alternate && m2.delete(null === n2.key ? w : n2.key), g2 = f(n2, g2, w), null === u ? l2 = n2 : u.sibling = n2, u = n2);
        a && m2.forEach(function(a2) {
          return b(e2, a2);
        });
        I && tg(e2, w);
        return l2;
      }
      function J(a2, d2, f2, h2) {
        "object" === typeof f2 && null !== f2 && f2.type === ya && null === f2.key && (f2 = f2.props.children);
        if ("object" === typeof f2 && null !== f2) {
          switch (f2.$$typeof) {
            case va:
              a: {
                for (var k2 = f2.key, l2 = d2; null !== l2; ) {
                  if (l2.key === k2) {
                    k2 = f2.type;
                    if (k2 === ya) {
                      if (7 === l2.tag) {
                        c(a2, l2.sibling);
                        d2 = e(l2, f2.props.children);
                        d2.return = a2;
                        a2 = d2;
                        break a;
                      }
                    } else if (l2.elementType === k2 || "object" === typeof k2 && null !== k2 && k2.$$typeof === Ha && Ng(k2) === l2.type) {
                      c(a2, l2.sibling);
                      d2 = e(l2, f2.props);
                      d2.ref = Lg(a2, l2, f2);
                      d2.return = a2;
                      a2 = d2;
                      break a;
                    }
                    c(a2, l2);
                    break;
                  } else b(a2, l2);
                  l2 = l2.sibling;
                }
                f2.type === ya ? (d2 = Tg(f2.props.children, a2.mode, h2, f2.key), d2.return = a2, a2 = d2) : (h2 = Rg(f2.type, f2.key, f2.props, null, a2.mode, h2), h2.ref = Lg(a2, d2, f2), h2.return = a2, a2 = h2);
              }
              return g(a2);
            case wa:
              a: {
                for (l2 = f2.key; null !== d2; ) {
                  if (d2.key === l2) if (4 === d2.tag && d2.stateNode.containerInfo === f2.containerInfo && d2.stateNode.implementation === f2.implementation) {
                    c(a2, d2.sibling);
                    d2 = e(d2, f2.children || []);
                    d2.return = a2;
                    a2 = d2;
                    break a;
                  } else {
                    c(a2, d2);
                    break;
                  }
                  else b(a2, d2);
                  d2 = d2.sibling;
                }
                d2 = Sg(f2, a2.mode, h2);
                d2.return = a2;
                a2 = d2;
              }
              return g(a2);
            case Ha:
              return l2 = f2._init, J(a2, d2, l2(f2._payload), h2);
          }
          if (eb(f2)) return n(a2, d2, f2, h2);
          if (Ka(f2)) return t(a2, d2, f2, h2);
          Mg(a2, f2);
        }
        return "string" === typeof f2 && "" !== f2 || "number" === typeof f2 ? (f2 = "" + f2, null !== d2 && 6 === d2.tag ? (c(a2, d2.sibling), d2 = e(d2, f2), d2.return = a2, a2 = d2) : (c(a2, d2), d2 = Qg(f2, a2.mode, h2), d2.return = a2, a2 = d2), g(a2)) : c(a2, d2);
      }
      return J;
    }
    var Ug = Og(true);
    var Vg = Og(false);
    var Wg = Uf(null);
    var Xg = null;
    var Yg = null;
    var Zg = null;
    function $g() {
      Zg = Yg = Xg = null;
    }
    function ah(a) {
      var b = Wg.current;
      E(Wg);
      a._currentValue = b;
    }
    function bh(a, b, c) {
      for (; null !== a; ) {
        var d = a.alternate;
        (a.childLanes & b) !== b ? (a.childLanes |= b, null !== d && (d.childLanes |= b)) : null !== d && (d.childLanes & b) !== b && (d.childLanes |= b);
        if (a === c) break;
        a = a.return;
      }
    }
    function ch(a, b) {
      Xg = a;
      Zg = Yg = null;
      a = a.dependencies;
      null !== a && null !== a.firstContext && (0 !== (a.lanes & b) && (dh = true), a.firstContext = null);
    }
    function eh(a) {
      var b = a._currentValue;
      if (Zg !== a) if (a = { context: a, memoizedValue: b, next: null }, null === Yg) {
        if (null === Xg) throw Error(p(308));
        Yg = a;
        Xg.dependencies = { lanes: 0, firstContext: a };
      } else Yg = Yg.next = a;
      return b;
    }
    var fh = null;
    function gh(a) {
      null === fh ? fh = [a] : fh.push(a);
    }
    function hh(a, b, c, d) {
      var e = b.interleaved;
      null === e ? (c.next = c, gh(b)) : (c.next = e.next, e.next = c);
      b.interleaved = c;
      return ih(a, d);
    }
    function ih(a, b) {
      a.lanes |= b;
      var c = a.alternate;
      null !== c && (c.lanes |= b);
      c = a;
      for (a = a.return; null !== a; ) a.childLanes |= b, c = a.alternate, null !== c && (c.childLanes |= b), c = a, a = a.return;
      return 3 === c.tag ? c.stateNode : null;
    }
    var jh = false;
    function kh(a) {
      a.updateQueue = { baseState: a.memoizedState, firstBaseUpdate: null, lastBaseUpdate: null, shared: { pending: null, interleaved: null, lanes: 0 }, effects: null };
    }
    function lh(a, b) {
      a = a.updateQueue;
      b.updateQueue === a && (b.updateQueue = { baseState: a.baseState, firstBaseUpdate: a.firstBaseUpdate, lastBaseUpdate: a.lastBaseUpdate, shared: a.shared, effects: a.effects });
    }
    function mh(a, b) {
      return { eventTime: a, lane: b, tag: 0, payload: null, callback: null, next: null };
    }
    function nh(a, b, c) {
      var d = a.updateQueue;
      if (null === d) return null;
      d = d.shared;
      if (0 !== (K & 2)) {
        var e = d.pending;
        null === e ? b.next = b : (b.next = e.next, e.next = b);
        d.pending = b;
        return ih(a, c);
      }
      e = d.interleaved;
      null === e ? (b.next = b, gh(d)) : (b.next = e.next, e.next = b);
      d.interleaved = b;
      return ih(a, c);
    }
    function oh(a, b, c) {
      b = b.updateQueue;
      if (null !== b && (b = b.shared, 0 !== (c & 4194240))) {
        var d = b.lanes;
        d &= a.pendingLanes;
        c |= d;
        b.lanes = c;
        Cc(a, c);
      }
    }
    function ph(a, b) {
      var c = a.updateQueue, d = a.alternate;
      if (null !== d && (d = d.updateQueue, c === d)) {
        var e = null, f = null;
        c = c.firstBaseUpdate;
        if (null !== c) {
          do {
            var g = { eventTime: c.eventTime, lane: c.lane, tag: c.tag, payload: c.payload, callback: c.callback, next: null };
            null === f ? e = f = g : f = f.next = g;
            c = c.next;
          } while (null !== c);
          null === f ? e = f = b : f = f.next = b;
        } else e = f = b;
        c = { baseState: d.baseState, firstBaseUpdate: e, lastBaseUpdate: f, shared: d.shared, effects: d.effects };
        a.updateQueue = c;
        return;
      }
      a = c.lastBaseUpdate;
      null === a ? c.firstBaseUpdate = b : a.next = b;
      c.lastBaseUpdate = b;
    }
    function qh(a, b, c, d) {
      var e = a.updateQueue;
      jh = false;
      var f = e.firstBaseUpdate, g = e.lastBaseUpdate, h = e.shared.pending;
      if (null !== h) {
        e.shared.pending = null;
        var k = h, l = k.next;
        k.next = null;
        null === g ? f = l : g.next = l;
        g = k;
        var m = a.alternate;
        null !== m && (m = m.updateQueue, h = m.lastBaseUpdate, h !== g && (null === h ? m.firstBaseUpdate = l : h.next = l, m.lastBaseUpdate = k));
      }
      if (null !== f) {
        var q = e.baseState;
        g = 0;
        m = l = k = null;
        h = f;
        do {
          var r = h.lane, y = h.eventTime;
          if ((d & r) === r) {
            null !== m && (m = m.next = {
              eventTime: y,
              lane: 0,
              tag: h.tag,
              payload: h.payload,
              callback: h.callback,
              next: null
            });
            a: {
              var n = a, t = h;
              r = b;
              y = c;
              switch (t.tag) {
                case 1:
                  n = t.payload;
                  if ("function" === typeof n) {
                    q = n.call(y, q, r);
                    break a;
                  }
                  q = n;
                  break a;
                case 3:
                  n.flags = n.flags & -65537 | 128;
                case 0:
                  n = t.payload;
                  r = "function" === typeof n ? n.call(y, q, r) : n;
                  if (null === r || void 0 === r) break a;
                  q = A({}, q, r);
                  break a;
                case 2:
                  jh = true;
              }
            }
            null !== h.callback && 0 !== h.lane && (a.flags |= 64, r = e.effects, null === r ? e.effects = [h] : r.push(h));
          } else y = { eventTime: y, lane: r, tag: h.tag, payload: h.payload, callback: h.callback, next: null }, null === m ? (l = m = y, k = q) : m = m.next = y, g |= r;
          h = h.next;
          if (null === h) if (h = e.shared.pending, null === h) break;
          else r = h, h = r.next, r.next = null, e.lastBaseUpdate = r, e.shared.pending = null;
        } while (1);
        null === m && (k = q);
        e.baseState = k;
        e.firstBaseUpdate = l;
        e.lastBaseUpdate = m;
        b = e.shared.interleaved;
        if (null !== b) {
          e = b;
          do
            g |= e.lane, e = e.next;
          while (e !== b);
        } else null === f && (e.shared.lanes = 0);
        rh |= g;
        a.lanes = g;
        a.memoizedState = q;
      }
    }
    function sh(a, b, c) {
      a = b.effects;
      b.effects = null;
      if (null !== a) for (b = 0; b < a.length; b++) {
        var d = a[b], e = d.callback;
        if (null !== e) {
          d.callback = null;
          d = c;
          if ("function" !== typeof e) throw Error(p(191, e));
          e.call(d);
        }
      }
    }
    var th = {};
    var uh = Uf(th);
    var vh = Uf(th);
    var wh = Uf(th);
    function xh(a) {
      if (a === th) throw Error(p(174));
      return a;
    }
    function yh(a, b) {
      G(wh, b);
      G(vh, a);
      G(uh, th);
      a = b.nodeType;
      switch (a) {
        case 9:
        case 11:
          b = (b = b.documentElement) ? b.namespaceURI : lb(null, "");
          break;
        default:
          a = 8 === a ? b.parentNode : b, b = a.namespaceURI || null, a = a.tagName, b = lb(b, a);
      }
      E(uh);
      G(uh, b);
    }
    function zh() {
      E(uh);
      E(vh);
      E(wh);
    }
    function Ah(a) {
      xh(wh.current);
      var b = xh(uh.current);
      var c = lb(b, a.type);
      b !== c && (G(vh, a), G(uh, c));
    }
    function Bh(a) {
      vh.current === a && (E(uh), E(vh));
    }
    var L = Uf(0);
    function Ch(a) {
      for (var b = a; null !== b; ) {
        if (13 === b.tag) {
          var c = b.memoizedState;
          if (null !== c && (c = c.dehydrated, null === c || "$?" === c.data || "$!" === c.data)) return b;
        } else if (19 === b.tag && void 0 !== b.memoizedProps.revealOrder) {
          if (0 !== (b.flags & 128)) return b;
        } else if (null !== b.child) {
          b.child.return = b;
          b = b.child;
          continue;
        }
        if (b === a) break;
        for (; null === b.sibling; ) {
          if (null === b.return || b.return === a) return null;
          b = b.return;
        }
        b.sibling.return = b.return;
        b = b.sibling;
      }
      return null;
    }
    var Dh = [];
    function Eh() {
      for (var a = 0; a < Dh.length; a++) Dh[a]._workInProgressVersionPrimary = null;
      Dh.length = 0;
    }
    var Fh = ua.ReactCurrentDispatcher;
    var Gh = ua.ReactCurrentBatchConfig;
    var Hh = 0;
    var M = null;
    var N = null;
    var O = null;
    var Ih = false;
    var Jh = false;
    var Kh = 0;
    var Lh = 0;
    function P() {
      throw Error(p(321));
    }
    function Mh(a, b) {
      if (null === b) return false;
      for (var c = 0; c < b.length && c < a.length; c++) if (!He(a[c], b[c])) return false;
      return true;
    }
    function Nh(a, b, c, d, e, f) {
      Hh = f;
      M = b;
      b.memoizedState = null;
      b.updateQueue = null;
      b.lanes = 0;
      Fh.current = null === a || null === a.memoizedState ? Oh : Ph;
      a = c(d, e);
      if (Jh) {
        f = 0;
        do {
          Jh = false;
          Kh = 0;
          if (25 <= f) throw Error(p(301));
          f += 1;
          O = N = null;
          b.updateQueue = null;
          Fh.current = Qh;
          a = c(d, e);
        } while (Jh);
      }
      Fh.current = Rh;
      b = null !== N && null !== N.next;
      Hh = 0;
      O = N = M = null;
      Ih = false;
      if (b) throw Error(p(300));
      return a;
    }
    function Sh() {
      var a = 0 !== Kh;
      Kh = 0;
      return a;
    }
    function Th() {
      var a = { memoizedState: null, baseState: null, baseQueue: null, queue: null, next: null };
      null === O ? M.memoizedState = O = a : O = O.next = a;
      return O;
    }
    function Uh() {
      if (null === N) {
        var a = M.alternate;
        a = null !== a ? a.memoizedState : null;
      } else a = N.next;
      var b = null === O ? M.memoizedState : O.next;
      if (null !== b) O = b, N = a;
      else {
        if (null === a) throw Error(p(310));
        N = a;
        a = { memoizedState: N.memoizedState, baseState: N.baseState, baseQueue: N.baseQueue, queue: N.queue, next: null };
        null === O ? M.memoizedState = O = a : O = O.next = a;
      }
      return O;
    }
    function Vh(a, b) {
      return "function" === typeof b ? b(a) : b;
    }
    function Wh(a) {
      var b = Uh(), c = b.queue;
      if (null === c) throw Error(p(311));
      c.lastRenderedReducer = a;
      var d = N, e = d.baseQueue, f = c.pending;
      if (null !== f) {
        if (null !== e) {
          var g = e.next;
          e.next = f.next;
          f.next = g;
        }
        d.baseQueue = e = f;
        c.pending = null;
      }
      if (null !== e) {
        f = e.next;
        d = d.baseState;
        var h = g = null, k = null, l = f;
        do {
          var m = l.lane;
          if ((Hh & m) === m) null !== k && (k = k.next = { lane: 0, action: l.action, hasEagerState: l.hasEagerState, eagerState: l.eagerState, next: null }), d = l.hasEagerState ? l.eagerState : a(d, l.action);
          else {
            var q = {
              lane: m,
              action: l.action,
              hasEagerState: l.hasEagerState,
              eagerState: l.eagerState,
              next: null
            };
            null === k ? (h = k = q, g = d) : k = k.next = q;
            M.lanes |= m;
            rh |= m;
          }
          l = l.next;
        } while (null !== l && l !== f);
        null === k ? g = d : k.next = h;
        He(d, b.memoizedState) || (dh = true);
        b.memoizedState = d;
        b.baseState = g;
        b.baseQueue = k;
        c.lastRenderedState = d;
      }
      a = c.interleaved;
      if (null !== a) {
        e = a;
        do
          f = e.lane, M.lanes |= f, rh |= f, e = e.next;
        while (e !== a);
      } else null === e && (c.lanes = 0);
      return [b.memoizedState, c.dispatch];
    }
    function Xh(a) {
      var b = Uh(), c = b.queue;
      if (null === c) throw Error(p(311));
      c.lastRenderedReducer = a;
      var d = c.dispatch, e = c.pending, f = b.memoizedState;
      if (null !== e) {
        c.pending = null;
        var g = e = e.next;
        do
          f = a(f, g.action), g = g.next;
        while (g !== e);
        He(f, b.memoizedState) || (dh = true);
        b.memoizedState = f;
        null === b.baseQueue && (b.baseState = f);
        c.lastRenderedState = f;
      }
      return [f, d];
    }
    function Yh() {
    }
    function Zh(a, b) {
      var c = M, d = Uh(), e = b(), f = !He(d.memoizedState, e);
      f && (d.memoizedState = e, dh = true);
      d = d.queue;
      $h(ai.bind(null, c, d, a), [a]);
      if (d.getSnapshot !== b || f || null !== O && O.memoizedState.tag & 1) {
        c.flags |= 2048;
        bi(9, ci.bind(null, c, d, e, b), void 0, null);
        if (null === Q) throw Error(p(349));
        0 !== (Hh & 30) || di(c, b, e);
      }
      return e;
    }
    function di(a, b, c) {
      a.flags |= 16384;
      a = { getSnapshot: b, value: c };
      b = M.updateQueue;
      null === b ? (b = { lastEffect: null, stores: null }, M.updateQueue = b, b.stores = [a]) : (c = b.stores, null === c ? b.stores = [a] : c.push(a));
    }
    function ci(a, b, c, d) {
      b.value = c;
      b.getSnapshot = d;
      ei(b) && fi(a);
    }
    function ai(a, b, c) {
      return c(function() {
        ei(b) && fi(a);
      });
    }
    function ei(a) {
      var b = a.getSnapshot;
      a = a.value;
      try {
        var c = b();
        return !He(a, c);
      } catch (d) {
        return true;
      }
    }
    function fi(a) {
      var b = ih(a, 1);
      null !== b && gi(b, a, 1, -1);
    }
    function hi(a) {
      var b = Th();
      "function" === typeof a && (a = a());
      b.memoizedState = b.baseState = a;
      a = { pending: null, interleaved: null, lanes: 0, dispatch: null, lastRenderedReducer: Vh, lastRenderedState: a };
      b.queue = a;
      a = a.dispatch = ii.bind(null, M, a);
      return [b.memoizedState, a];
    }
    function bi(a, b, c, d) {
      a = { tag: a, create: b, destroy: c, deps: d, next: null };
      b = M.updateQueue;
      null === b ? (b = { lastEffect: null, stores: null }, M.updateQueue = b, b.lastEffect = a.next = a) : (c = b.lastEffect, null === c ? b.lastEffect = a.next = a : (d = c.next, c.next = a, a.next = d, b.lastEffect = a));
      return a;
    }
    function ji() {
      return Uh().memoizedState;
    }
    function ki(a, b, c, d) {
      var e = Th();
      M.flags |= a;
      e.memoizedState = bi(1 | b, c, void 0, void 0 === d ? null : d);
    }
    function li(a, b, c, d) {
      var e = Uh();
      d = void 0 === d ? null : d;
      var f = void 0;
      if (null !== N) {
        var g = N.memoizedState;
        f = g.destroy;
        if (null !== d && Mh(d, g.deps)) {
          e.memoizedState = bi(b, c, f, d);
          return;
        }
      }
      M.flags |= a;
      e.memoizedState = bi(1 | b, c, f, d);
    }
    function mi(a, b) {
      return ki(8390656, 8, a, b);
    }
    function $h(a, b) {
      return li(2048, 8, a, b);
    }
    function ni(a, b) {
      return li(4, 2, a, b);
    }
    function oi(a, b) {
      return li(4, 4, a, b);
    }
    function pi(a, b) {
      if ("function" === typeof b) return a = a(), b(a), function() {
        b(null);
      };
      if (null !== b && void 0 !== b) return a = a(), b.current = a, function() {
        b.current = null;
      };
    }
    function qi(a, b, c) {
      c = null !== c && void 0 !== c ? c.concat([a]) : null;
      return li(4, 4, pi.bind(null, b, a), c);
    }
    function ri() {
    }
    function si(a, b) {
      var c = Uh();
      b = void 0 === b ? null : b;
      var d = c.memoizedState;
      if (null !== d && null !== b && Mh(b, d[1])) return d[0];
      c.memoizedState = [a, b];
      return a;
    }
    function ti(a, b) {
      var c = Uh();
      b = void 0 === b ? null : b;
      var d = c.memoizedState;
      if (null !== d && null !== b && Mh(b, d[1])) return d[0];
      a = a();
      c.memoizedState = [a, b];
      return a;
    }
    function ui(a, b, c) {
      if (0 === (Hh & 21)) return a.baseState && (a.baseState = false, dh = true), a.memoizedState = c;
      He(c, b) || (c = yc(), M.lanes |= c, rh |= c, a.baseState = true);
      return b;
    }
    function vi(a, b) {
      var c = C;
      C = 0 !== c && 4 > c ? c : 4;
      a(true);
      var d = Gh.transition;
      Gh.transition = {};
      try {
        a(false), b();
      } finally {
        C = c, Gh.transition = d;
      }
    }
    function wi() {
      return Uh().memoizedState;
    }
    function xi(a, b, c) {
      var d = yi(a);
      c = { lane: d, action: c, hasEagerState: false, eagerState: null, next: null };
      if (zi(a)) Ai(b, c);
      else if (c = hh(a, b, c, d), null !== c) {
        var e = R();
        gi(c, a, d, e);
        Bi(c, b, d);
      }
    }
    function ii(a, b, c) {
      var d = yi(a), e = { lane: d, action: c, hasEagerState: false, eagerState: null, next: null };
      if (zi(a)) Ai(b, e);
      else {
        var f = a.alternate;
        if (0 === a.lanes && (null === f || 0 === f.lanes) && (f = b.lastRenderedReducer, null !== f)) try {
          var g = b.lastRenderedState, h = f(g, c);
          e.hasEagerState = true;
          e.eagerState = h;
          if (He(h, g)) {
            var k = b.interleaved;
            null === k ? (e.next = e, gh(b)) : (e.next = k.next, k.next = e);
            b.interleaved = e;
            return;
          }
        } catch (l) {
        } finally {
        }
        c = hh(a, b, e, d);
        null !== c && (e = R(), gi(c, a, d, e), Bi(c, b, d));
      }
    }
    function zi(a) {
      var b = a.alternate;
      return a === M || null !== b && b === M;
    }
    function Ai(a, b) {
      Jh = Ih = true;
      var c = a.pending;
      null === c ? b.next = b : (b.next = c.next, c.next = b);
      a.pending = b;
    }
    function Bi(a, b, c) {
      if (0 !== (c & 4194240)) {
        var d = b.lanes;
        d &= a.pendingLanes;
        c |= d;
        b.lanes = c;
        Cc(a, c);
      }
    }
    var Rh = { readContext: eh, useCallback: P, useContext: P, useEffect: P, useImperativeHandle: P, useInsertionEffect: P, useLayoutEffect: P, useMemo: P, useReducer: P, useRef: P, useState: P, useDebugValue: P, useDeferredValue: P, useTransition: P, useMutableSource: P, useSyncExternalStore: P, useId: P, unstable_isNewReconciler: false };
    var Oh = { readContext: eh, useCallback: function(a, b) {
      Th().memoizedState = [a, void 0 === b ? null : b];
      return a;
    }, useContext: eh, useEffect: mi, useImperativeHandle: function(a, b, c) {
      c = null !== c && void 0 !== c ? c.concat([a]) : null;
      return ki(
        4194308,
        4,
        pi.bind(null, b, a),
        c
      );
    }, useLayoutEffect: function(a, b) {
      return ki(4194308, 4, a, b);
    }, useInsertionEffect: function(a, b) {
      return ki(4, 2, a, b);
    }, useMemo: function(a, b) {
      var c = Th();
      b = void 0 === b ? null : b;
      a = a();
      c.memoizedState = [a, b];
      return a;
    }, useReducer: function(a, b, c) {
      var d = Th();
      b = void 0 !== c ? c(b) : b;
      d.memoizedState = d.baseState = b;
      a = { pending: null, interleaved: null, lanes: 0, dispatch: null, lastRenderedReducer: a, lastRenderedState: b };
      d.queue = a;
      a = a.dispatch = xi.bind(null, M, a);
      return [d.memoizedState, a];
    }, useRef: function(a) {
      var b = Th();
      a = { current: a };
      return b.memoizedState = a;
    }, useState: hi, useDebugValue: ri, useDeferredValue: function(a) {
      return Th().memoizedState = a;
    }, useTransition: function() {
      var a = hi(false), b = a[0];
      a = vi.bind(null, a[1]);
      Th().memoizedState = a;
      return [b, a];
    }, useMutableSource: function() {
    }, useSyncExternalStore: function(a, b, c) {
      var d = M, e = Th();
      if (I) {
        if (void 0 === c) throw Error(p(407));
        c = c();
      } else {
        c = b();
        if (null === Q) throw Error(p(349));
        0 !== (Hh & 30) || di(d, b, c);
      }
      e.memoizedState = c;
      var f = { value: c, getSnapshot: b };
      e.queue = f;
      mi(ai.bind(
        null,
        d,
        f,
        a
      ), [a]);
      d.flags |= 2048;
      bi(9, ci.bind(null, d, f, c, b), void 0, null);
      return c;
    }, useId: function() {
      var a = Th(), b = Q.identifierPrefix;
      if (I) {
        var c = sg;
        var d = rg;
        c = (d & ~(1 << 32 - oc(d) - 1)).toString(32) + c;
        b = ":" + b + "R" + c;
        c = Kh++;
        0 < c && (b += "H" + c.toString(32));
        b += ":";
      } else c = Lh++, b = ":" + b + "r" + c.toString(32) + ":";
      return a.memoizedState = b;
    }, unstable_isNewReconciler: false };
    var Ph = {
      readContext: eh,
      useCallback: si,
      useContext: eh,
      useEffect: $h,
      useImperativeHandle: qi,
      useInsertionEffect: ni,
      useLayoutEffect: oi,
      useMemo: ti,
      useReducer: Wh,
      useRef: ji,
      useState: function() {
        return Wh(Vh);
      },
      useDebugValue: ri,
      useDeferredValue: function(a) {
        var b = Uh();
        return ui(b, N.memoizedState, a);
      },
      useTransition: function() {
        var a = Wh(Vh)[0], b = Uh().memoizedState;
        return [a, b];
      },
      useMutableSource: Yh,
      useSyncExternalStore: Zh,
      useId: wi,
      unstable_isNewReconciler: false
    };
    var Qh = { readContext: eh, useCallback: si, useContext: eh, useEffect: $h, useImperativeHandle: qi, useInsertionEffect: ni, useLayoutEffect: oi, useMemo: ti, useReducer: Xh, useRef: ji, useState: function() {
      return Xh(Vh);
    }, useDebugValue: ri, useDeferredValue: function(a) {
      var b = Uh();
      return null === N ? b.memoizedState = a : ui(b, N.memoizedState, a);
    }, useTransition: function() {
      var a = Xh(Vh)[0], b = Uh().memoizedState;
      return [a, b];
    }, useMutableSource: Yh, useSyncExternalStore: Zh, useId: wi, unstable_isNewReconciler: false };
    function Ci(a, b) {
      if (a && a.defaultProps) {
        b = A({}, b);
        a = a.defaultProps;
        for (var c in a) void 0 === b[c] && (b[c] = a[c]);
        return b;
      }
      return b;
    }
    function Di(a, b, c, d) {
      b = a.memoizedState;
      c = c(d, b);
      c = null === c || void 0 === c ? b : A({}, b, c);
      a.memoizedState = c;
      0 === a.lanes && (a.updateQueue.baseState = c);
    }
    var Ei = { isMounted: function(a) {
      return (a = a._reactInternals) ? Vb(a) === a : false;
    }, enqueueSetState: function(a, b, c) {
      a = a._reactInternals;
      var d = R(), e = yi(a), f = mh(d, e);
      f.payload = b;
      void 0 !== c && null !== c && (f.callback = c);
      b = nh(a, f, e);
      null !== b && (gi(b, a, e, d), oh(b, a, e));
    }, enqueueReplaceState: function(a, b, c) {
      a = a._reactInternals;
      var d = R(), e = yi(a), f = mh(d, e);
      f.tag = 1;
      f.payload = b;
      void 0 !== c && null !== c && (f.callback = c);
      b = nh(a, f, e);
      null !== b && (gi(b, a, e, d), oh(b, a, e));
    }, enqueueForceUpdate: function(a, b) {
      a = a._reactInternals;
      var c = R(), d = yi(a), e = mh(c, d);
      e.tag = 2;
      void 0 !== b && null !== b && (e.callback = b);
      b = nh(a, e, d);
      null !== b && (gi(b, a, d, c), oh(b, a, d));
    } };
    function Fi(a, b, c, d, e, f, g) {
      a = a.stateNode;
      return "function" === typeof a.shouldComponentUpdate ? a.shouldComponentUpdate(d, f, g) : b.prototype && b.prototype.isPureReactComponent ? !Ie(c, d) || !Ie(e, f) : true;
    }
    function Gi(a, b, c) {
      var d = false, e = Vf;
      var f = b.contextType;
      "object" === typeof f && null !== f ? f = eh(f) : (e = Zf(b) ? Xf : H.current, d = b.contextTypes, f = (d = null !== d && void 0 !== d) ? Yf(a, e) : Vf);
      b = new b(c, f);
      a.memoizedState = null !== b.state && void 0 !== b.state ? b.state : null;
      b.updater = Ei;
      a.stateNode = b;
      b._reactInternals = a;
      d && (a = a.stateNode, a.__reactInternalMemoizedUnmaskedChildContext = e, a.__reactInternalMemoizedMaskedChildContext = f);
      return b;
    }
    function Hi(a, b, c, d) {
      a = b.state;
      "function" === typeof b.componentWillReceiveProps && b.componentWillReceiveProps(c, d);
      "function" === typeof b.UNSAFE_componentWillReceiveProps && b.UNSAFE_componentWillReceiveProps(c, d);
      b.state !== a && Ei.enqueueReplaceState(b, b.state, null);
    }
    function Ii(a, b, c, d) {
      var e = a.stateNode;
      e.props = c;
      e.state = a.memoizedState;
      e.refs = {};
      kh(a);
      var f = b.contextType;
      "object" === typeof f && null !== f ? e.context = eh(f) : (f = Zf(b) ? Xf : H.current, e.context = Yf(a, f));
      e.state = a.memoizedState;
      f = b.getDerivedStateFromProps;
      "function" === typeof f && (Di(a, b, f, c), e.state = a.memoizedState);
      "function" === typeof b.getDerivedStateFromProps || "function" === typeof e.getSnapshotBeforeUpdate || "function" !== typeof e.UNSAFE_componentWillMount && "function" !== typeof e.componentWillMount || (b = e.state, "function" === typeof e.componentWillMount && e.componentWillMount(), "function" === typeof e.UNSAFE_componentWillMount && e.UNSAFE_componentWillMount(), b !== e.state && Ei.enqueueReplaceState(e, e.state, null), qh(a, c, e, d), e.state = a.memoizedState);
      "function" === typeof e.componentDidMount && (a.flags |= 4194308);
    }
    function Ji(a, b) {
      try {
        var c = "", d = b;
        do
          c += Pa(d), d = d.return;
        while (d);
        var e = c;
      } catch (f) {
        e = "\nError generating stack: " + f.message + "\n" + f.stack;
      }
      return { value: a, source: b, stack: e, digest: null };
    }
    function Ki(a, b, c) {
      return { value: a, source: null, stack: null != c ? c : null, digest: null != b ? b : null };
    }
    function Li(a, b) {
      try {
        console.error(b.value);
      } catch (c) {
        setTimeout(function() {
          throw c;
        });
      }
    }
    var Mi = "function" === typeof WeakMap ? WeakMap : Map;
    function Ni(a, b, c) {
      c = mh(-1, c);
      c.tag = 3;
      c.payload = { element: null };
      var d = b.value;
      c.callback = function() {
        Oi || (Oi = true, Pi = d);
        Li(a, b);
      };
      return c;
    }
    function Qi(a, b, c) {
      c = mh(-1, c);
      c.tag = 3;
      var d = a.type.getDerivedStateFromError;
      if ("function" === typeof d) {
        var e = b.value;
        c.payload = function() {
          return d(e);
        };
        c.callback = function() {
          Li(a, b);
        };
      }
      var f = a.stateNode;
      null !== f && "function" === typeof f.componentDidCatch && (c.callback = function() {
        Li(a, b);
        "function" !== typeof d && (null === Ri ? Ri = /* @__PURE__ */ new Set([this]) : Ri.add(this));
        var c2 = b.stack;
        this.componentDidCatch(b.value, { componentStack: null !== c2 ? c2 : "" });
      });
      return c;
    }
    function Si(a, b, c) {
      var d = a.pingCache;
      if (null === d) {
        d = a.pingCache = new Mi();
        var e = /* @__PURE__ */ new Set();
        d.set(b, e);
      } else e = d.get(b), void 0 === e && (e = /* @__PURE__ */ new Set(), d.set(b, e));
      e.has(c) || (e.add(c), a = Ti.bind(null, a, b, c), b.then(a, a));
    }
    function Ui(a) {
      do {
        var b;
        if (b = 13 === a.tag) b = a.memoizedState, b = null !== b ? null !== b.dehydrated ? true : false : true;
        if (b) return a;
        a = a.return;
      } while (null !== a);
      return null;
    }
    function Vi(a, b, c, d, e) {
      if (0 === (a.mode & 1)) return a === b ? a.flags |= 65536 : (a.flags |= 128, c.flags |= 131072, c.flags &= -52805, 1 === c.tag && (null === c.alternate ? c.tag = 17 : (b = mh(-1, 1), b.tag = 2, nh(c, b, 1))), c.lanes |= 1), a;
      a.flags |= 65536;
      a.lanes = e;
      return a;
    }
    var Wi = ua.ReactCurrentOwner;
    var dh = false;
    function Xi(a, b, c, d) {
      b.child = null === a ? Vg(b, null, c, d) : Ug(b, a.child, c, d);
    }
    function Yi(a, b, c, d, e) {
      c = c.render;
      var f = b.ref;
      ch(b, e);
      d = Nh(a, b, c, d, f, e);
      c = Sh();
      if (null !== a && !dh) return b.updateQueue = a.updateQueue, b.flags &= -2053, a.lanes &= ~e, Zi(a, b, e);
      I && c && vg(b);
      b.flags |= 1;
      Xi(a, b, d, e);
      return b.child;
    }
    function $i(a, b, c, d, e) {
      if (null === a) {
        var f = c.type;
        if ("function" === typeof f && !aj(f) && void 0 === f.defaultProps && null === c.compare && void 0 === c.defaultProps) return b.tag = 15, b.type = f, bj(a, b, f, d, e);
        a = Rg(c.type, null, d, b, b.mode, e);
        a.ref = b.ref;
        a.return = b;
        return b.child = a;
      }
      f = a.child;
      if (0 === (a.lanes & e)) {
        var g = f.memoizedProps;
        c = c.compare;
        c = null !== c ? c : Ie;
        if (c(g, d) && a.ref === b.ref) return Zi(a, b, e);
      }
      b.flags |= 1;
      a = Pg(f, d);
      a.ref = b.ref;
      a.return = b;
      return b.child = a;
    }
    function bj(a, b, c, d, e) {
      if (null !== a) {
        var f = a.memoizedProps;
        if (Ie(f, d) && a.ref === b.ref) if (dh = false, b.pendingProps = d = f, 0 !== (a.lanes & e)) 0 !== (a.flags & 131072) && (dh = true);
        else return b.lanes = a.lanes, Zi(a, b, e);
      }
      return cj(a, b, c, d, e);
    }
    function dj(a, b, c) {
      var d = b.pendingProps, e = d.children, f = null !== a ? a.memoizedState : null;
      if ("hidden" === d.mode) if (0 === (b.mode & 1)) b.memoizedState = { baseLanes: 0, cachePool: null, transitions: null }, G(ej, fj), fj |= c;
      else {
        if (0 === (c & 1073741824)) return a = null !== f ? f.baseLanes | c : c, b.lanes = b.childLanes = 1073741824, b.memoizedState = { baseLanes: a, cachePool: null, transitions: null }, b.updateQueue = null, G(ej, fj), fj |= a, null;
        b.memoizedState = { baseLanes: 0, cachePool: null, transitions: null };
        d = null !== f ? f.baseLanes : c;
        G(ej, fj);
        fj |= d;
      }
      else null !== f ? (d = f.baseLanes | c, b.memoizedState = null) : d = c, G(ej, fj), fj |= d;
      Xi(a, b, e, c);
      return b.child;
    }
    function gj(a, b) {
      var c = b.ref;
      if (null === a && null !== c || null !== a && a.ref !== c) b.flags |= 512, b.flags |= 2097152;
    }
    function cj(a, b, c, d, e) {
      var f = Zf(c) ? Xf : H.current;
      f = Yf(b, f);
      ch(b, e);
      c = Nh(a, b, c, d, f, e);
      d = Sh();
      if (null !== a && !dh) return b.updateQueue = a.updateQueue, b.flags &= -2053, a.lanes &= ~e, Zi(a, b, e);
      I && d && vg(b);
      b.flags |= 1;
      Xi(a, b, c, e);
      return b.child;
    }
    function hj(a, b, c, d, e) {
      if (Zf(c)) {
        var f = true;
        cg(b);
      } else f = false;
      ch(b, e);
      if (null === b.stateNode) ij(a, b), Gi(b, c, d), Ii(b, c, d, e), d = true;
      else if (null === a) {
        var g = b.stateNode, h = b.memoizedProps;
        g.props = h;
        var k = g.context, l = c.contextType;
        "object" === typeof l && null !== l ? l = eh(l) : (l = Zf(c) ? Xf : H.current, l = Yf(b, l));
        var m = c.getDerivedStateFromProps, q = "function" === typeof m || "function" === typeof g.getSnapshotBeforeUpdate;
        q || "function" !== typeof g.UNSAFE_componentWillReceiveProps && "function" !== typeof g.componentWillReceiveProps || (h !== d || k !== l) && Hi(b, g, d, l);
        jh = false;
        var r = b.memoizedState;
        g.state = r;
        qh(b, d, g, e);
        k = b.memoizedState;
        h !== d || r !== k || Wf.current || jh ? ("function" === typeof m && (Di(b, c, m, d), k = b.memoizedState), (h = jh || Fi(b, c, h, d, r, k, l)) ? (q || "function" !== typeof g.UNSAFE_componentWillMount && "function" !== typeof g.componentWillMount || ("function" === typeof g.componentWillMount && g.componentWillMount(), "function" === typeof g.UNSAFE_componentWillMount && g.UNSAFE_componentWillMount()), "function" === typeof g.componentDidMount && (b.flags |= 4194308)) : ("function" === typeof g.componentDidMount && (b.flags |= 4194308), b.memoizedProps = d, b.memoizedState = k), g.props = d, g.state = k, g.context = l, d = h) : ("function" === typeof g.componentDidMount && (b.flags |= 4194308), d = false);
      } else {
        g = b.stateNode;
        lh(a, b);
        h = b.memoizedProps;
        l = b.type === b.elementType ? h : Ci(b.type, h);
        g.props = l;
        q = b.pendingProps;
        r = g.context;
        k = c.contextType;
        "object" === typeof k && null !== k ? k = eh(k) : (k = Zf(c) ? Xf : H.current, k = Yf(b, k));
        var y = c.getDerivedStateFromProps;
        (m = "function" === typeof y || "function" === typeof g.getSnapshotBeforeUpdate) || "function" !== typeof g.UNSAFE_componentWillReceiveProps && "function" !== typeof g.componentWillReceiveProps || (h !== q || r !== k) && Hi(b, g, d, k);
        jh = false;
        r = b.memoizedState;
        g.state = r;
        qh(b, d, g, e);
        var n = b.memoizedState;
        h !== q || r !== n || Wf.current || jh ? ("function" === typeof y && (Di(b, c, y, d), n = b.memoizedState), (l = jh || Fi(b, c, l, d, r, n, k) || false) ? (m || "function" !== typeof g.UNSAFE_componentWillUpdate && "function" !== typeof g.componentWillUpdate || ("function" === typeof g.componentWillUpdate && g.componentWillUpdate(d, n, k), "function" === typeof g.UNSAFE_componentWillUpdate && g.UNSAFE_componentWillUpdate(d, n, k)), "function" === typeof g.componentDidUpdate && (b.flags |= 4), "function" === typeof g.getSnapshotBeforeUpdate && (b.flags |= 1024)) : ("function" !== typeof g.componentDidUpdate || h === a.memoizedProps && r === a.memoizedState || (b.flags |= 4), "function" !== typeof g.getSnapshotBeforeUpdate || h === a.memoizedProps && r === a.memoizedState || (b.flags |= 1024), b.memoizedProps = d, b.memoizedState = n), g.props = d, g.state = n, g.context = k, d = l) : ("function" !== typeof g.componentDidUpdate || h === a.memoizedProps && r === a.memoizedState || (b.flags |= 4), "function" !== typeof g.getSnapshotBeforeUpdate || h === a.memoizedProps && r === a.memoizedState || (b.flags |= 1024), d = false);
      }
      return jj(a, b, c, d, f, e);
    }
    function jj(a, b, c, d, e, f) {
      gj(a, b);
      var g = 0 !== (b.flags & 128);
      if (!d && !g) return e && dg(b, c, false), Zi(a, b, f);
      d = b.stateNode;
      Wi.current = b;
      var h = g && "function" !== typeof c.getDerivedStateFromError ? null : d.render();
      b.flags |= 1;
      null !== a && g ? (b.child = Ug(b, a.child, null, f), b.child = Ug(b, null, h, f)) : Xi(a, b, h, f);
      b.memoizedState = d.state;
      e && dg(b, c, true);
      return b.child;
    }
    function kj(a) {
      var b = a.stateNode;
      b.pendingContext ? ag(a, b.pendingContext, b.pendingContext !== b.context) : b.context && ag(a, b.context, false);
      yh(a, b.containerInfo);
    }
    function lj(a, b, c, d, e) {
      Ig();
      Jg(e);
      b.flags |= 256;
      Xi(a, b, c, d);
      return b.child;
    }
    var mj = { dehydrated: null, treeContext: null, retryLane: 0 };
    function nj(a) {
      return { baseLanes: a, cachePool: null, transitions: null };
    }
    function oj(a, b, c) {
      var d = b.pendingProps, e = L.current, f = false, g = 0 !== (b.flags & 128), h;
      (h = g) || (h = null !== a && null === a.memoizedState ? false : 0 !== (e & 2));
      if (h) f = true, b.flags &= -129;
      else if (null === a || null !== a.memoizedState) e |= 1;
      G(L, e & 1);
      if (null === a) {
        Eg(b);
        a = b.memoizedState;
        if (null !== a && (a = a.dehydrated, null !== a)) return 0 === (b.mode & 1) ? b.lanes = 1 : "$!" === a.data ? b.lanes = 8 : b.lanes = 1073741824, null;
        g = d.children;
        a = d.fallback;
        return f ? (d = b.mode, f = b.child, g = { mode: "hidden", children: g }, 0 === (d & 1) && null !== f ? (f.childLanes = 0, f.pendingProps = g) : f = pj(g, d, 0, null), a = Tg(a, d, c, null), f.return = b, a.return = b, f.sibling = a, b.child = f, b.child.memoizedState = nj(c), b.memoizedState = mj, a) : qj(b, g);
      }
      e = a.memoizedState;
      if (null !== e && (h = e.dehydrated, null !== h)) return rj(a, b, g, d, h, e, c);
      if (f) {
        f = d.fallback;
        g = b.mode;
        e = a.child;
        h = e.sibling;
        var k = { mode: "hidden", children: d.children };
        0 === (g & 1) && b.child !== e ? (d = b.child, d.childLanes = 0, d.pendingProps = k, b.deletions = null) : (d = Pg(e, k), d.subtreeFlags = e.subtreeFlags & 14680064);
        null !== h ? f = Pg(h, f) : (f = Tg(f, g, c, null), f.flags |= 2);
        f.return = b;
        d.return = b;
        d.sibling = f;
        b.child = d;
        d = f;
        f = b.child;
        g = a.child.memoizedState;
        g = null === g ? nj(c) : { baseLanes: g.baseLanes | c, cachePool: null, transitions: g.transitions };
        f.memoizedState = g;
        f.childLanes = a.childLanes & ~c;
        b.memoizedState = mj;
        return d;
      }
      f = a.child;
      a = f.sibling;
      d = Pg(f, { mode: "visible", children: d.children });
      0 === (b.mode & 1) && (d.lanes = c);
      d.return = b;
      d.sibling = null;
      null !== a && (c = b.deletions, null === c ? (b.deletions = [a], b.flags |= 16) : c.push(a));
      b.child = d;
      b.memoizedState = null;
      return d;
    }
    function qj(a, b) {
      b = pj({ mode: "visible", children: b }, a.mode, 0, null);
      b.return = a;
      return a.child = b;
    }
    function sj(a, b, c, d) {
      null !== d && Jg(d);
      Ug(b, a.child, null, c);
      a = qj(b, b.pendingProps.children);
      a.flags |= 2;
      b.memoizedState = null;
      return a;
    }
    function rj(a, b, c, d, e, f, g) {
      if (c) {
        if (b.flags & 256) return b.flags &= -257, d = Ki(Error(p(422))), sj(a, b, g, d);
        if (null !== b.memoizedState) return b.child = a.child, b.flags |= 128, null;
        f = d.fallback;
        e = b.mode;
        d = pj({ mode: "visible", children: d.children }, e, 0, null);
        f = Tg(f, e, g, null);
        f.flags |= 2;
        d.return = b;
        f.return = b;
        d.sibling = f;
        b.child = d;
        0 !== (b.mode & 1) && Ug(b, a.child, null, g);
        b.child.memoizedState = nj(g);
        b.memoizedState = mj;
        return f;
      }
      if (0 === (b.mode & 1)) return sj(a, b, g, null);
      if ("$!" === e.data) {
        d = e.nextSibling && e.nextSibling.dataset;
        if (d) var h = d.dgst;
        d = h;
        f = Error(p(419));
        d = Ki(f, d, void 0);
        return sj(a, b, g, d);
      }
      h = 0 !== (g & a.childLanes);
      if (dh || h) {
        d = Q;
        if (null !== d) {
          switch (g & -g) {
            case 4:
              e = 2;
              break;
            case 16:
              e = 8;
              break;
            case 64:
            case 128:
            case 256:
            case 512:
            case 1024:
            case 2048:
            case 4096:
            case 8192:
            case 16384:
            case 32768:
            case 65536:
            case 131072:
            case 262144:
            case 524288:
            case 1048576:
            case 2097152:
            case 4194304:
            case 8388608:
            case 16777216:
            case 33554432:
            case 67108864:
              e = 32;
              break;
            case 536870912:
              e = 268435456;
              break;
            default:
              e = 0;
          }
          e = 0 !== (e & (d.suspendedLanes | g)) ? 0 : e;
          0 !== e && e !== f.retryLane && (f.retryLane = e, ih(a, e), gi(d, a, e, -1));
        }
        tj();
        d = Ki(Error(p(421)));
        return sj(a, b, g, d);
      }
      if ("$?" === e.data) return b.flags |= 128, b.child = a.child, b = uj.bind(null, a), e._reactRetry = b, null;
      a = f.treeContext;
      yg = Lf(e.nextSibling);
      xg = b;
      I = true;
      zg = null;
      null !== a && (og[pg++] = rg, og[pg++] = sg, og[pg++] = qg, rg = a.id, sg = a.overflow, qg = b);
      b = qj(b, d.children);
      b.flags |= 4096;
      return b;
    }
    function vj(a, b, c) {
      a.lanes |= b;
      var d = a.alternate;
      null !== d && (d.lanes |= b);
      bh(a.return, b, c);
    }
    function wj(a, b, c, d, e) {
      var f = a.memoizedState;
      null === f ? a.memoizedState = { isBackwards: b, rendering: null, renderingStartTime: 0, last: d, tail: c, tailMode: e } : (f.isBackwards = b, f.rendering = null, f.renderingStartTime = 0, f.last = d, f.tail = c, f.tailMode = e);
    }
    function xj(a, b, c) {
      var d = b.pendingProps, e = d.revealOrder, f = d.tail;
      Xi(a, b, d.children, c);
      d = L.current;
      if (0 !== (d & 2)) d = d & 1 | 2, b.flags |= 128;
      else {
        if (null !== a && 0 !== (a.flags & 128)) a: for (a = b.child; null !== a; ) {
          if (13 === a.tag) null !== a.memoizedState && vj(a, c, b);
          else if (19 === a.tag) vj(a, c, b);
          else if (null !== a.child) {
            a.child.return = a;
            a = a.child;
            continue;
          }
          if (a === b) break a;
          for (; null === a.sibling; ) {
            if (null === a.return || a.return === b) break a;
            a = a.return;
          }
          a.sibling.return = a.return;
          a = a.sibling;
        }
        d &= 1;
      }
      G(L, d);
      if (0 === (b.mode & 1)) b.memoizedState = null;
      else switch (e) {
        case "forwards":
          c = b.child;
          for (e = null; null !== c; ) a = c.alternate, null !== a && null === Ch(a) && (e = c), c = c.sibling;
          c = e;
          null === c ? (e = b.child, b.child = null) : (e = c.sibling, c.sibling = null);
          wj(b, false, e, c, f);
          break;
        case "backwards":
          c = null;
          e = b.child;
          for (b.child = null; null !== e; ) {
            a = e.alternate;
            if (null !== a && null === Ch(a)) {
              b.child = e;
              break;
            }
            a = e.sibling;
            e.sibling = c;
            c = e;
            e = a;
          }
          wj(b, true, c, null, f);
          break;
        case "together":
          wj(b, false, null, null, void 0);
          break;
        default:
          b.memoizedState = null;
      }
      return b.child;
    }
    function ij(a, b) {
      0 === (b.mode & 1) && null !== a && (a.alternate = null, b.alternate = null, b.flags |= 2);
    }
    function Zi(a, b, c) {
      null !== a && (b.dependencies = a.dependencies);
      rh |= b.lanes;
      if (0 === (c & b.childLanes)) return null;
      if (null !== a && b.child !== a.child) throw Error(p(153));
      if (null !== b.child) {
        a = b.child;
        c = Pg(a, a.pendingProps);
        b.child = c;
        for (c.return = b; null !== a.sibling; ) a = a.sibling, c = c.sibling = Pg(a, a.pendingProps), c.return = b;
        c.sibling = null;
      }
      return b.child;
    }
    function yj(a, b, c) {
      switch (b.tag) {
        case 3:
          kj(b);
          Ig();
          break;
        case 5:
          Ah(b);
          break;
        case 1:
          Zf(b.type) && cg(b);
          break;
        case 4:
          yh(b, b.stateNode.containerInfo);
          break;
        case 10:
          var d = b.type._context, e = b.memoizedProps.value;
          G(Wg, d._currentValue);
          d._currentValue = e;
          break;
        case 13:
          d = b.memoizedState;
          if (null !== d) {
            if (null !== d.dehydrated) return G(L, L.current & 1), b.flags |= 128, null;
            if (0 !== (c & b.child.childLanes)) return oj(a, b, c);
            G(L, L.current & 1);
            a = Zi(a, b, c);
            return null !== a ? a.sibling : null;
          }
          G(L, L.current & 1);
          break;
        case 19:
          d = 0 !== (c & b.childLanes);
          if (0 !== (a.flags & 128)) {
            if (d) return xj(a, b, c);
            b.flags |= 128;
          }
          e = b.memoizedState;
          null !== e && (e.rendering = null, e.tail = null, e.lastEffect = null);
          G(L, L.current);
          if (d) break;
          else return null;
        case 22:
        case 23:
          return b.lanes = 0, dj(a, b, c);
      }
      return Zi(a, b, c);
    }
    var zj;
    var Aj;
    var Bj;
    var Cj;
    zj = function(a, b) {
      for (var c = b.child; null !== c; ) {
        if (5 === c.tag || 6 === c.tag) a.appendChild(c.stateNode);
        else if (4 !== c.tag && null !== c.child) {
          c.child.return = c;
          c = c.child;
          continue;
        }
        if (c === b) break;
        for (; null === c.sibling; ) {
          if (null === c.return || c.return === b) return;
          c = c.return;
        }
        c.sibling.return = c.return;
        c = c.sibling;
      }
    };
    Aj = function() {
    };
    Bj = function(a, b, c, d) {
      var e = a.memoizedProps;
      if (e !== d) {
        a = b.stateNode;
        xh(uh.current);
        var f = null;
        switch (c) {
          case "input":
            e = Ya(a, e);
            d = Ya(a, d);
            f = [];
            break;
          case "select":
            e = A({}, e, { value: void 0 });
            d = A({}, d, { value: void 0 });
            f = [];
            break;
          case "textarea":
            e = gb(a, e);
            d = gb(a, d);
            f = [];
            break;
          default:
            "function" !== typeof e.onClick && "function" === typeof d.onClick && (a.onclick = Bf);
        }
        ub(c, d);
        var g;
        c = null;
        for (l in e) if (!d.hasOwnProperty(l) && e.hasOwnProperty(l) && null != e[l]) if ("style" === l) {
          var h = e[l];
          for (g in h) h.hasOwnProperty(g) && (c || (c = {}), c[g] = "");
        } else "dangerouslySetInnerHTML" !== l && "children" !== l && "suppressContentEditableWarning" !== l && "suppressHydrationWarning" !== l && "autoFocus" !== l && (ea.hasOwnProperty(l) ? f || (f = []) : (f = f || []).push(l, null));
        for (l in d) {
          var k = d[l];
          h = null != e ? e[l] : void 0;
          if (d.hasOwnProperty(l) && k !== h && (null != k || null != h)) if ("style" === l) if (h) {
            for (g in h) !h.hasOwnProperty(g) || k && k.hasOwnProperty(g) || (c || (c = {}), c[g] = "");
            for (g in k) k.hasOwnProperty(g) && h[g] !== k[g] && (c || (c = {}), c[g] = k[g]);
          } else c || (f || (f = []), f.push(
            l,
            c
          )), c = k;
          else "dangerouslySetInnerHTML" === l ? (k = k ? k.__html : void 0, h = h ? h.__html : void 0, null != k && h !== k && (f = f || []).push(l, k)) : "children" === l ? "string" !== typeof k && "number" !== typeof k || (f = f || []).push(l, "" + k) : "suppressContentEditableWarning" !== l && "suppressHydrationWarning" !== l && (ea.hasOwnProperty(l) ? (null != k && "onScroll" === l && D("scroll", a), f || h === k || (f = [])) : (f = f || []).push(l, k));
        }
        c && (f = f || []).push("style", c);
        var l = f;
        if (b.updateQueue = l) b.flags |= 4;
      }
    };
    Cj = function(a, b, c, d) {
      c !== d && (b.flags |= 4);
    };
    function Dj(a, b) {
      if (!I) switch (a.tailMode) {
        case "hidden":
          b = a.tail;
          for (var c = null; null !== b; ) null !== b.alternate && (c = b), b = b.sibling;
          null === c ? a.tail = null : c.sibling = null;
          break;
        case "collapsed":
          c = a.tail;
          for (var d = null; null !== c; ) null !== c.alternate && (d = c), c = c.sibling;
          null === d ? b || null === a.tail ? a.tail = null : a.tail.sibling = null : d.sibling = null;
      }
    }
    function S(a) {
      var b = null !== a.alternate && a.alternate.child === a.child, c = 0, d = 0;
      if (b) for (var e = a.child; null !== e; ) c |= e.lanes | e.childLanes, d |= e.subtreeFlags & 14680064, d |= e.flags & 14680064, e.return = a, e = e.sibling;
      else for (e = a.child; null !== e; ) c |= e.lanes | e.childLanes, d |= e.subtreeFlags, d |= e.flags, e.return = a, e = e.sibling;
      a.subtreeFlags |= d;
      a.childLanes = c;
      return b;
    }
    function Ej(a, b, c) {
      var d = b.pendingProps;
      wg(b);
      switch (b.tag) {
        case 2:
        case 16:
        case 15:
        case 0:
        case 11:
        case 7:
        case 8:
        case 12:
        case 9:
        case 14:
          return S(b), null;
        case 1:
          return Zf(b.type) && $f(), S(b), null;
        case 3:
          d = b.stateNode;
          zh();
          E(Wf);
          E(H);
          Eh();
          d.pendingContext && (d.context = d.pendingContext, d.pendingContext = null);
          if (null === a || null === a.child) Gg(b) ? b.flags |= 4 : null === a || a.memoizedState.isDehydrated && 0 === (b.flags & 256) || (b.flags |= 1024, null !== zg && (Fj(zg), zg = null));
          Aj(a, b);
          S(b);
          return null;
        case 5:
          Bh(b);
          var e = xh(wh.current);
          c = b.type;
          if (null !== a && null != b.stateNode) Bj(a, b, c, d, e), a.ref !== b.ref && (b.flags |= 512, b.flags |= 2097152);
          else {
            if (!d) {
              if (null === b.stateNode) throw Error(p(166));
              S(b);
              return null;
            }
            a = xh(uh.current);
            if (Gg(b)) {
              d = b.stateNode;
              c = b.type;
              var f = b.memoizedProps;
              d[Of] = b;
              d[Pf] = f;
              a = 0 !== (b.mode & 1);
              switch (c) {
                case "dialog":
                  D("cancel", d);
                  D("close", d);
                  break;
                case "iframe":
                case "object":
                case "embed":
                  D("load", d);
                  break;
                case "video":
                case "audio":
                  for (e = 0; e < lf.length; e++) D(lf[e], d);
                  break;
                case "source":
                  D("error", d);
                  break;
                case "img":
                case "image":
                case "link":
                  D(
                    "error",
                    d
                  );
                  D("load", d);
                  break;
                case "details":
                  D("toggle", d);
                  break;
                case "input":
                  Za(d, f);
                  D("invalid", d);
                  break;
                case "select":
                  d._wrapperState = { wasMultiple: !!f.multiple };
                  D("invalid", d);
                  break;
                case "textarea":
                  hb(d, f), D("invalid", d);
              }
              ub(c, f);
              e = null;
              for (var g in f) if (f.hasOwnProperty(g)) {
                var h = f[g];
                "children" === g ? "string" === typeof h ? d.textContent !== h && (true !== f.suppressHydrationWarning && Af(d.textContent, h, a), e = ["children", h]) : "number" === typeof h && d.textContent !== "" + h && (true !== f.suppressHydrationWarning && Af(
                  d.textContent,
                  h,
                  a
                ), e = ["children", "" + h]) : ea.hasOwnProperty(g) && null != h && "onScroll" === g && D("scroll", d);
              }
              switch (c) {
                case "input":
                  Va(d);
                  db(d, f, true);
                  break;
                case "textarea":
                  Va(d);
                  jb(d);
                  break;
                case "select":
                case "option":
                  break;
                default:
                  "function" === typeof f.onClick && (d.onclick = Bf);
              }
              d = e;
              b.updateQueue = d;
              null !== d && (b.flags |= 4);
            } else {
              g = 9 === e.nodeType ? e : e.ownerDocument;
              "http://www.w3.org/1999/xhtml" === a && (a = kb(c));
              "http://www.w3.org/1999/xhtml" === a ? "script" === c ? (a = g.createElement("div"), a.innerHTML = "<script><\/script>", a = a.removeChild(a.firstChild)) : "string" === typeof d.is ? a = g.createElement(c, { is: d.is }) : (a = g.createElement(c), "select" === c && (g = a, d.multiple ? g.multiple = true : d.size && (g.size = d.size))) : a = g.createElementNS(a, c);
              a[Of] = b;
              a[Pf] = d;
              zj(a, b, false, false);
              b.stateNode = a;
              a: {
                g = vb(c, d);
                switch (c) {
                  case "dialog":
                    D("cancel", a);
                    D("close", a);
                    e = d;
                    break;
                  case "iframe":
                  case "object":
                  case "embed":
                    D("load", a);
                    e = d;
                    break;
                  case "video":
                  case "audio":
                    for (e = 0; e < lf.length; e++) D(lf[e], a);
                    e = d;
                    break;
                  case "source":
                    D("error", a);
                    e = d;
                    break;
                  case "img":
                  case "image":
                  case "link":
                    D(
                      "error",
                      a
                    );
                    D("load", a);
                    e = d;
                    break;
                  case "details":
                    D("toggle", a);
                    e = d;
                    break;
                  case "input":
                    Za(a, d);
                    e = Ya(a, d);
                    D("invalid", a);
                    break;
                  case "option":
                    e = d;
                    break;
                  case "select":
                    a._wrapperState = { wasMultiple: !!d.multiple };
                    e = A({}, d, { value: void 0 });
                    D("invalid", a);
                    break;
                  case "textarea":
                    hb(a, d);
                    e = gb(a, d);
                    D("invalid", a);
                    break;
                  default:
                    e = d;
                }
                ub(c, e);
                h = e;
                for (f in h) if (h.hasOwnProperty(f)) {
                  var k = h[f];
                  "style" === f ? sb(a, k) : "dangerouslySetInnerHTML" === f ? (k = k ? k.__html : void 0, null != k && nb(a, k)) : "children" === f ? "string" === typeof k ? ("textarea" !== c || "" !== k) && ob(a, k) : "number" === typeof k && ob(a, "" + k) : "suppressContentEditableWarning" !== f && "suppressHydrationWarning" !== f && "autoFocus" !== f && (ea.hasOwnProperty(f) ? null != k && "onScroll" === f && D("scroll", a) : null != k && ta(a, f, k, g));
                }
                switch (c) {
                  case "input":
                    Va(a);
                    db(a, d, false);
                    break;
                  case "textarea":
                    Va(a);
                    jb(a);
                    break;
                  case "option":
                    null != d.value && a.setAttribute("value", "" + Sa(d.value));
                    break;
                  case "select":
                    a.multiple = !!d.multiple;
                    f = d.value;
                    null != f ? fb(a, !!d.multiple, f, false) : null != d.defaultValue && fb(
                      a,
                      !!d.multiple,
                      d.defaultValue,
                      true
                    );
                    break;
                  default:
                    "function" === typeof e.onClick && (a.onclick = Bf);
                }
                switch (c) {
                  case "button":
                  case "input":
                  case "select":
                  case "textarea":
                    d = !!d.autoFocus;
                    break a;
                  case "img":
                    d = true;
                    break a;
                  default:
                    d = false;
                }
              }
              d && (b.flags |= 4);
            }
            null !== b.ref && (b.flags |= 512, b.flags |= 2097152);
          }
          S(b);
          return null;
        case 6:
          if (a && null != b.stateNode) Cj(a, b, a.memoizedProps, d);
          else {
            if ("string" !== typeof d && null === b.stateNode) throw Error(p(166));
            c = xh(wh.current);
            xh(uh.current);
            if (Gg(b)) {
              d = b.stateNode;
              c = b.memoizedProps;
              d[Of] = b;
              if (f = d.nodeValue !== c) {
                if (a = xg, null !== a) switch (a.tag) {
                  case 3:
                    Af(d.nodeValue, c, 0 !== (a.mode & 1));
                    break;
                  case 5:
                    true !== a.memoizedProps.suppressHydrationWarning && Af(d.nodeValue, c, 0 !== (a.mode & 1));
                }
              }
              f && (b.flags |= 4);
            } else d = (9 === c.nodeType ? c : c.ownerDocument).createTextNode(d), d[Of] = b, b.stateNode = d;
          }
          S(b);
          return null;
        case 13:
          E(L);
          d = b.memoizedState;
          if (null === a || null !== a.memoizedState && null !== a.memoizedState.dehydrated) {
            if (I && null !== yg && 0 !== (b.mode & 1) && 0 === (b.flags & 128)) Hg(), Ig(), b.flags |= 98560, f = false;
            else if (f = Gg(b), null !== d && null !== d.dehydrated) {
              if (null === a) {
                if (!f) throw Error(p(318));
                f = b.memoizedState;
                f = null !== f ? f.dehydrated : null;
                if (!f) throw Error(p(317));
                f[Of] = b;
              } else Ig(), 0 === (b.flags & 128) && (b.memoizedState = null), b.flags |= 4;
              S(b);
              f = false;
            } else null !== zg && (Fj(zg), zg = null), f = true;
            if (!f) return b.flags & 65536 ? b : null;
          }
          if (0 !== (b.flags & 128)) return b.lanes = c, b;
          d = null !== d;
          d !== (null !== a && null !== a.memoizedState) && d && (b.child.flags |= 8192, 0 !== (b.mode & 1) && (null === a || 0 !== (L.current & 1) ? 0 === T && (T = 3) : tj()));
          null !== b.updateQueue && (b.flags |= 4);
          S(b);
          return null;
        case 4:
          return zh(), Aj(a, b), null === a && sf(b.stateNode.containerInfo), S(b), null;
        case 10:
          return ah(b.type._context), S(b), null;
        case 17:
          return Zf(b.type) && $f(), S(b), null;
        case 19:
          E(L);
          f = b.memoizedState;
          if (null === f) return S(b), null;
          d = 0 !== (b.flags & 128);
          g = f.rendering;
          if (null === g) if (d) Dj(f, false);
          else {
            if (0 !== T || null !== a && 0 !== (a.flags & 128)) for (a = b.child; null !== a; ) {
              g = Ch(a);
              if (null !== g) {
                b.flags |= 128;
                Dj(f, false);
                d = g.updateQueue;
                null !== d && (b.updateQueue = d, b.flags |= 4);
                b.subtreeFlags = 0;
                d = c;
                for (c = b.child; null !== c; ) f = c, a = d, f.flags &= 14680066, g = f.alternate, null === g ? (f.childLanes = 0, f.lanes = a, f.child = null, f.subtreeFlags = 0, f.memoizedProps = null, f.memoizedState = null, f.updateQueue = null, f.dependencies = null, f.stateNode = null) : (f.childLanes = g.childLanes, f.lanes = g.lanes, f.child = g.child, f.subtreeFlags = 0, f.deletions = null, f.memoizedProps = g.memoizedProps, f.memoizedState = g.memoizedState, f.updateQueue = g.updateQueue, f.type = g.type, a = g.dependencies, f.dependencies = null === a ? null : { lanes: a.lanes, firstContext: a.firstContext }), c = c.sibling;
                G(L, L.current & 1 | 2);
                return b.child;
              }
              a = a.sibling;
            }
            null !== f.tail && B() > Gj && (b.flags |= 128, d = true, Dj(f, false), b.lanes = 4194304);
          }
          else {
            if (!d) if (a = Ch(g), null !== a) {
              if (b.flags |= 128, d = true, c = a.updateQueue, null !== c && (b.updateQueue = c, b.flags |= 4), Dj(f, true), null === f.tail && "hidden" === f.tailMode && !g.alternate && !I) return S(b), null;
            } else 2 * B() - f.renderingStartTime > Gj && 1073741824 !== c && (b.flags |= 128, d = true, Dj(f, false), b.lanes = 4194304);
            f.isBackwards ? (g.sibling = b.child, b.child = g) : (c = f.last, null !== c ? c.sibling = g : b.child = g, f.last = g);
          }
          if (null !== f.tail) return b = f.tail, f.rendering = b, f.tail = b.sibling, f.renderingStartTime = B(), b.sibling = null, c = L.current, G(L, d ? c & 1 | 2 : c & 1), b;
          S(b);
          return null;
        case 22:
        case 23:
          return Hj(), d = null !== b.memoizedState, null !== a && null !== a.memoizedState !== d && (b.flags |= 8192), d && 0 !== (b.mode & 1) ? 0 !== (fj & 1073741824) && (S(b), b.subtreeFlags & 6 && (b.flags |= 8192)) : S(b), null;
        case 24:
          return null;
        case 25:
          return null;
      }
      throw Error(p(156, b.tag));
    }
    function Ij(a, b) {
      wg(b);
      switch (b.tag) {
        case 1:
          return Zf(b.type) && $f(), a = b.flags, a & 65536 ? (b.flags = a & -65537 | 128, b) : null;
        case 3:
          return zh(), E(Wf), E(H), Eh(), a = b.flags, 0 !== (a & 65536) && 0 === (a & 128) ? (b.flags = a & -65537 | 128, b) : null;
        case 5:
          return Bh(b), null;
        case 13:
          E(L);
          a = b.memoizedState;
          if (null !== a && null !== a.dehydrated) {
            if (null === b.alternate) throw Error(p(340));
            Ig();
          }
          a = b.flags;
          return a & 65536 ? (b.flags = a & -65537 | 128, b) : null;
        case 19:
          return E(L), null;
        case 4:
          return zh(), null;
        case 10:
          return ah(b.type._context), null;
        case 22:
        case 23:
          return Hj(), null;
        case 24:
          return null;
        default:
          return null;
      }
    }
    var Jj = false;
    var U = false;
    var Kj = "function" === typeof WeakSet ? WeakSet : Set;
    var V = null;
    function Lj(a, b) {
      var c = a.ref;
      if (null !== c) if ("function" === typeof c) try {
        c(null);
      } catch (d) {
        W(a, b, d);
      }
      else c.current = null;
    }
    function Mj(a, b, c) {
      try {
        c();
      } catch (d) {
        W(a, b, d);
      }
    }
    var Nj = false;
    function Oj(a, b) {
      Cf = dd;
      a = Me();
      if (Ne(a)) {
        if ("selectionStart" in a) var c = { start: a.selectionStart, end: a.selectionEnd };
        else a: {
          c = (c = a.ownerDocument) && c.defaultView || window;
          var d = c.getSelection && c.getSelection();
          if (d && 0 !== d.rangeCount) {
            c = d.anchorNode;
            var e = d.anchorOffset, f = d.focusNode;
            d = d.focusOffset;
            try {
              c.nodeType, f.nodeType;
            } catch (F) {
              c = null;
              break a;
            }
            var g = 0, h = -1, k = -1, l = 0, m = 0, q = a, r = null;
            b: for (; ; ) {
              for (var y; ; ) {
                q !== c || 0 !== e && 3 !== q.nodeType || (h = g + e);
                q !== f || 0 !== d && 3 !== q.nodeType || (k = g + d);
                3 === q.nodeType && (g += q.nodeValue.length);
                if (null === (y = q.firstChild)) break;
                r = q;
                q = y;
              }
              for (; ; ) {
                if (q === a) break b;
                r === c && ++l === e && (h = g);
                r === f && ++m === d && (k = g);
                if (null !== (y = q.nextSibling)) break;
                q = r;
                r = q.parentNode;
              }
              q = y;
            }
            c = -1 === h || -1 === k ? null : { start: h, end: k };
          } else c = null;
        }
        c = c || { start: 0, end: 0 };
      } else c = null;
      Df = { focusedElem: a, selectionRange: c };
      dd = false;
      for (V = b; null !== V; ) if (b = V, a = b.child, 0 !== (b.subtreeFlags & 1028) && null !== a) a.return = b, V = a;
      else for (; null !== V; ) {
        b = V;
        try {
          var n = b.alternate;
          if (0 !== (b.flags & 1024)) switch (b.tag) {
            case 0:
            case 11:
            case 15:
              break;
            case 1:
              if (null !== n) {
                var t = n.memoizedProps, J = n.memoizedState, x = b.stateNode, w = x.getSnapshotBeforeUpdate(b.elementType === b.type ? t : Ci(b.type, t), J);
                x.__reactInternalSnapshotBeforeUpdate = w;
              }
              break;
            case 3:
              var u = b.stateNode.containerInfo;
              1 === u.nodeType ? u.textContent = "" : 9 === u.nodeType && u.documentElement && u.removeChild(u.documentElement);
              break;
            case 5:
            case 6:
            case 4:
            case 17:
              break;
            default:
              throw Error(p(163));
          }
        } catch (F) {
          W(b, b.return, F);
        }
        a = b.sibling;
        if (null !== a) {
          a.return = b.return;
          V = a;
          break;
        }
        V = b.return;
      }
      n = Nj;
      Nj = false;
      return n;
    }
    function Pj(a, b, c) {
      var d = b.updateQueue;
      d = null !== d ? d.lastEffect : null;
      if (null !== d) {
        var e = d = d.next;
        do {
          if ((e.tag & a) === a) {
            var f = e.destroy;
            e.destroy = void 0;
            void 0 !== f && Mj(b, c, f);
          }
          e = e.next;
        } while (e !== d);
      }
    }
    function Qj(a, b) {
      b = b.updateQueue;
      b = null !== b ? b.lastEffect : null;
      if (null !== b) {
        var c = b = b.next;
        do {
          if ((c.tag & a) === a) {
            var d = c.create;
            c.destroy = d();
          }
          c = c.next;
        } while (c !== b);
      }
    }
    function Rj(a) {
      var b = a.ref;
      if (null !== b) {
        var c = a.stateNode;
        switch (a.tag) {
          case 5:
            a = c;
            break;
          default:
            a = c;
        }
        "function" === typeof b ? b(a) : b.current = a;
      }
    }
    function Sj(a) {
      var b = a.alternate;
      null !== b && (a.alternate = null, Sj(b));
      a.child = null;
      a.deletions = null;
      a.sibling = null;
      5 === a.tag && (b = a.stateNode, null !== b && (delete b[Of], delete b[Pf], delete b[of], delete b[Qf], delete b[Rf]));
      a.stateNode = null;
      a.return = null;
      a.dependencies = null;
      a.memoizedProps = null;
      a.memoizedState = null;
      a.pendingProps = null;
      a.stateNode = null;
      a.updateQueue = null;
    }
    function Tj(a) {
      return 5 === a.tag || 3 === a.tag || 4 === a.tag;
    }
    function Uj(a) {
      a: for (; ; ) {
        for (; null === a.sibling; ) {
          if (null === a.return || Tj(a.return)) return null;
          a = a.return;
        }
        a.sibling.return = a.return;
        for (a = a.sibling; 5 !== a.tag && 6 !== a.tag && 18 !== a.tag; ) {
          if (a.flags & 2) continue a;
          if (null === a.child || 4 === a.tag) continue a;
          else a.child.return = a, a = a.child;
        }
        if (!(a.flags & 2)) return a.stateNode;
      }
    }
    function Vj(a, b, c) {
      var d = a.tag;
      if (5 === d || 6 === d) a = a.stateNode, b ? 8 === c.nodeType ? c.parentNode.insertBefore(a, b) : c.insertBefore(a, b) : (8 === c.nodeType ? (b = c.parentNode, b.insertBefore(a, c)) : (b = c, b.appendChild(a)), c = c._reactRootContainer, null !== c && void 0 !== c || null !== b.onclick || (b.onclick = Bf));
      else if (4 !== d && (a = a.child, null !== a)) for (Vj(a, b, c), a = a.sibling; null !== a; ) Vj(a, b, c), a = a.sibling;
    }
    function Wj(a, b, c) {
      var d = a.tag;
      if (5 === d || 6 === d) a = a.stateNode, b ? c.insertBefore(a, b) : c.appendChild(a);
      else if (4 !== d && (a = a.child, null !== a)) for (Wj(a, b, c), a = a.sibling; null !== a; ) Wj(a, b, c), a = a.sibling;
    }
    var X = null;
    var Xj = false;
    function Yj(a, b, c) {
      for (c = c.child; null !== c; ) Zj(a, b, c), c = c.sibling;
    }
    function Zj(a, b, c) {
      if (lc && "function" === typeof lc.onCommitFiberUnmount) try {
        lc.onCommitFiberUnmount(kc, c);
      } catch (h) {
      }
      switch (c.tag) {
        case 5:
          U || Lj(c, b);
        case 6:
          var d = X, e = Xj;
          X = null;
          Yj(a, b, c);
          X = d;
          Xj = e;
          null !== X && (Xj ? (a = X, c = c.stateNode, 8 === a.nodeType ? a.parentNode.removeChild(c) : a.removeChild(c)) : X.removeChild(c.stateNode));
          break;
        case 18:
          null !== X && (Xj ? (a = X, c = c.stateNode, 8 === a.nodeType ? Kf(a.parentNode, c) : 1 === a.nodeType && Kf(a, c), bd(a)) : Kf(X, c.stateNode));
          break;
        case 4:
          d = X;
          e = Xj;
          X = c.stateNode.containerInfo;
          Xj = true;
          Yj(a, b, c);
          X = d;
          Xj = e;
          break;
        case 0:
        case 11:
        case 14:
        case 15:
          if (!U && (d = c.updateQueue, null !== d && (d = d.lastEffect, null !== d))) {
            e = d = d.next;
            do {
              var f = e, g = f.destroy;
              f = f.tag;
              void 0 !== g && (0 !== (f & 2) ? Mj(c, b, g) : 0 !== (f & 4) && Mj(c, b, g));
              e = e.next;
            } while (e !== d);
          }
          Yj(a, b, c);
          break;
        case 1:
          if (!U && (Lj(c, b), d = c.stateNode, "function" === typeof d.componentWillUnmount)) try {
            d.props = c.memoizedProps, d.state = c.memoizedState, d.componentWillUnmount();
          } catch (h) {
            W(c, b, h);
          }
          Yj(a, b, c);
          break;
        case 21:
          Yj(a, b, c);
          break;
        case 22:
          c.mode & 1 ? (U = (d = U) || null !== c.memoizedState, Yj(a, b, c), U = d) : Yj(a, b, c);
          break;
        default:
          Yj(a, b, c);
      }
    }
    function ak(a) {
      var b = a.updateQueue;
      if (null !== b) {
        a.updateQueue = null;
        var c = a.stateNode;
        null === c && (c = a.stateNode = new Kj());
        b.forEach(function(b2) {
          var d = bk.bind(null, a, b2);
          c.has(b2) || (c.add(b2), b2.then(d, d));
        });
      }
    }
    function ck(a, b) {
      var c = b.deletions;
      if (null !== c) for (var d = 0; d < c.length; d++) {
        var e = c[d];
        try {
          var f = a, g = b, h = g;
          a: for (; null !== h; ) {
            switch (h.tag) {
              case 5:
                X = h.stateNode;
                Xj = false;
                break a;
              case 3:
                X = h.stateNode.containerInfo;
                Xj = true;
                break a;
              case 4:
                X = h.stateNode.containerInfo;
                Xj = true;
                break a;
            }
            h = h.return;
          }
          if (null === X) throw Error(p(160));
          Zj(f, g, e);
          X = null;
          Xj = false;
          var k = e.alternate;
          null !== k && (k.return = null);
          e.return = null;
        } catch (l) {
          W(e, b, l);
        }
      }
      if (b.subtreeFlags & 12854) for (b = b.child; null !== b; ) dk(b, a), b = b.sibling;
    }
    function dk(a, b) {
      var c = a.alternate, d = a.flags;
      switch (a.tag) {
        case 0:
        case 11:
        case 14:
        case 15:
          ck(b, a);
          ek(a);
          if (d & 4) {
            try {
              Pj(3, a, a.return), Qj(3, a);
            } catch (t) {
              W(a, a.return, t);
            }
            try {
              Pj(5, a, a.return);
            } catch (t) {
              W(a, a.return, t);
            }
          }
          break;
        case 1:
          ck(b, a);
          ek(a);
          d & 512 && null !== c && Lj(c, c.return);
          break;
        case 5:
          ck(b, a);
          ek(a);
          d & 512 && null !== c && Lj(c, c.return);
          if (a.flags & 32) {
            var e = a.stateNode;
            try {
              ob(e, "");
            } catch (t) {
              W(a, a.return, t);
            }
          }
          if (d & 4 && (e = a.stateNode, null != e)) {
            var f = a.memoizedProps, g = null !== c ? c.memoizedProps : f, h = a.type, k = a.updateQueue;
            a.updateQueue = null;
            if (null !== k) try {
              "input" === h && "radio" === f.type && null != f.name && ab(e, f);
              vb(h, g);
              var l = vb(h, f);
              for (g = 0; g < k.length; g += 2) {
                var m = k[g], q = k[g + 1];
                "style" === m ? sb(e, q) : "dangerouslySetInnerHTML" === m ? nb(e, q) : "children" === m ? ob(e, q) : ta(e, m, q, l);
              }
              switch (h) {
                case "input":
                  bb(e, f);
                  break;
                case "textarea":
                  ib(e, f);
                  break;
                case "select":
                  var r = e._wrapperState.wasMultiple;
                  e._wrapperState.wasMultiple = !!f.multiple;
                  var y = f.value;
                  null != y ? fb(e, !!f.multiple, y, false) : r !== !!f.multiple && (null != f.defaultValue ? fb(
                    e,
                    !!f.multiple,
                    f.defaultValue,
                    true
                  ) : fb(e, !!f.multiple, f.multiple ? [] : "", false));
              }
              e[Pf] = f;
            } catch (t) {
              W(a, a.return, t);
            }
          }
          break;
        case 6:
          ck(b, a);
          ek(a);
          if (d & 4) {
            if (null === a.stateNode) throw Error(p(162));
            e = a.stateNode;
            f = a.memoizedProps;
            try {
              e.nodeValue = f;
            } catch (t) {
              W(a, a.return, t);
            }
          }
          break;
        case 3:
          ck(b, a);
          ek(a);
          if (d & 4 && null !== c && c.memoizedState.isDehydrated) try {
            bd(b.containerInfo);
          } catch (t) {
            W(a, a.return, t);
          }
          break;
        case 4:
          ck(b, a);
          ek(a);
          break;
        case 13:
          ck(b, a);
          ek(a);
          e = a.child;
          e.flags & 8192 && (f = null !== e.memoizedState, e.stateNode.isHidden = f, !f || null !== e.alternate && null !== e.alternate.memoizedState || (fk = B()));
          d & 4 && ak(a);
          break;
        case 22:
          m = null !== c && null !== c.memoizedState;
          a.mode & 1 ? (U = (l = U) || m, ck(b, a), U = l) : ck(b, a);
          ek(a);
          if (d & 8192) {
            l = null !== a.memoizedState;
            if ((a.stateNode.isHidden = l) && !m && 0 !== (a.mode & 1)) for (V = a, m = a.child; null !== m; ) {
              for (q = V = m; null !== V; ) {
                r = V;
                y = r.child;
                switch (r.tag) {
                  case 0:
                  case 11:
                  case 14:
                  case 15:
                    Pj(4, r, r.return);
                    break;
                  case 1:
                    Lj(r, r.return);
                    var n = r.stateNode;
                    if ("function" === typeof n.componentWillUnmount) {
                      d = r;
                      c = r.return;
                      try {
                        b = d, n.props = b.memoizedProps, n.state = b.memoizedState, n.componentWillUnmount();
                      } catch (t) {
                        W(d, c, t);
                      }
                    }
                    break;
                  case 5:
                    Lj(r, r.return);
                    break;
                  case 22:
                    if (null !== r.memoizedState) {
                      gk(q);
                      continue;
                    }
                }
                null !== y ? (y.return = r, V = y) : gk(q);
              }
              m = m.sibling;
            }
            a: for (m = null, q = a; ; ) {
              if (5 === q.tag) {
                if (null === m) {
                  m = q;
                  try {
                    e = q.stateNode, l ? (f = e.style, "function" === typeof f.setProperty ? f.setProperty("display", "none", "important") : f.display = "none") : (h = q.stateNode, k = q.memoizedProps.style, g = void 0 !== k && null !== k && k.hasOwnProperty("display") ? k.display : null, h.style.display = rb("display", g));
                  } catch (t) {
                    W(a, a.return, t);
                  }
                }
              } else if (6 === q.tag) {
                if (null === m) try {
                  q.stateNode.nodeValue = l ? "" : q.memoizedProps;
                } catch (t) {
                  W(a, a.return, t);
                }
              } else if ((22 !== q.tag && 23 !== q.tag || null === q.memoizedState || q === a) && null !== q.child) {
                q.child.return = q;
                q = q.child;
                continue;
              }
              if (q === a) break a;
              for (; null === q.sibling; ) {
                if (null === q.return || q.return === a) break a;
                m === q && (m = null);
                q = q.return;
              }
              m === q && (m = null);
              q.sibling.return = q.return;
              q = q.sibling;
            }
          }
          break;
        case 19:
          ck(b, a);
          ek(a);
          d & 4 && ak(a);
          break;
        case 21:
          break;
        default:
          ck(
            b,
            a
          ), ek(a);
      }
    }
    function ek(a) {
      var b = a.flags;
      if (b & 2) {
        try {
          a: {
            for (var c = a.return; null !== c; ) {
              if (Tj(c)) {
                var d = c;
                break a;
              }
              c = c.return;
            }
            throw Error(p(160));
          }
          switch (d.tag) {
            case 5:
              var e = d.stateNode;
              d.flags & 32 && (ob(e, ""), d.flags &= -33);
              var f = Uj(a);
              Wj(a, f, e);
              break;
            case 3:
            case 4:
              var g = d.stateNode.containerInfo, h = Uj(a);
              Vj(a, h, g);
              break;
            default:
              throw Error(p(161));
          }
        } catch (k) {
          W(a, a.return, k);
        }
        a.flags &= -3;
      }
      b & 4096 && (a.flags &= -4097);
    }
    function hk(a, b, c) {
      V = a;
      ik(a, b, c);
    }
    function ik(a, b, c) {
      for (var d = 0 !== (a.mode & 1); null !== V; ) {
        var e = V, f = e.child;
        if (22 === e.tag && d) {
          var g = null !== e.memoizedState || Jj;
          if (!g) {
            var h = e.alternate, k = null !== h && null !== h.memoizedState || U;
            h = Jj;
            var l = U;
            Jj = g;
            if ((U = k) && !l) for (V = e; null !== V; ) g = V, k = g.child, 22 === g.tag && null !== g.memoizedState ? jk(e) : null !== k ? (k.return = g, V = k) : jk(e);
            for (; null !== f; ) V = f, ik(f, b, c), f = f.sibling;
            V = e;
            Jj = h;
            U = l;
          }
          kk(a, b, c);
        } else 0 !== (e.subtreeFlags & 8772) && null !== f ? (f.return = e, V = f) : kk(a, b, c);
      }
    }
    function kk(a) {
      for (; null !== V; ) {
        var b = V;
        if (0 !== (b.flags & 8772)) {
          var c = b.alternate;
          try {
            if (0 !== (b.flags & 8772)) switch (b.tag) {
              case 0:
              case 11:
              case 15:
                U || Qj(5, b);
                break;
              case 1:
                var d = b.stateNode;
                if (b.flags & 4 && !U) if (null === c) d.componentDidMount();
                else {
                  var e = b.elementType === b.type ? c.memoizedProps : Ci(b.type, c.memoizedProps);
                  d.componentDidUpdate(e, c.memoizedState, d.__reactInternalSnapshotBeforeUpdate);
                }
                var f = b.updateQueue;
                null !== f && sh(b, f, d);
                break;
              case 3:
                var g = b.updateQueue;
                if (null !== g) {
                  c = null;
                  if (null !== b.child) switch (b.child.tag) {
                    case 5:
                      c = b.child.stateNode;
                      break;
                    case 1:
                      c = b.child.stateNode;
                  }
                  sh(b, g, c);
                }
                break;
              case 5:
                var h = b.stateNode;
                if (null === c && b.flags & 4) {
                  c = h;
                  var k = b.memoizedProps;
                  switch (b.type) {
                    case "button":
                    case "input":
                    case "select":
                    case "textarea":
                      k.autoFocus && c.focus();
                      break;
                    case "img":
                      k.src && (c.src = k.src);
                  }
                }
                break;
              case 6:
                break;
              case 4:
                break;
              case 12:
                break;
              case 13:
                if (null === b.memoizedState) {
                  var l = b.alternate;
                  if (null !== l) {
                    var m = l.memoizedState;
                    if (null !== m) {
                      var q = m.dehydrated;
                      null !== q && bd(q);
                    }
                  }
                }
                break;
              case 19:
              case 17:
              case 21:
              case 22:
              case 23:
              case 25:
                break;
              default:
                throw Error(p(163));
            }
            U || b.flags & 512 && Rj(b);
          } catch (r) {
            W(b, b.return, r);
          }
        }
        if (b === a) {
          V = null;
          break;
        }
        c = b.sibling;
        if (null !== c) {
          c.return = b.return;
          V = c;
          break;
        }
        V = b.return;
      }
    }
    function gk(a) {
      for (; null !== V; ) {
        var b = V;
        if (b === a) {
          V = null;
          break;
        }
        var c = b.sibling;
        if (null !== c) {
          c.return = b.return;
          V = c;
          break;
        }
        V = b.return;
      }
    }
    function jk(a) {
      for (; null !== V; ) {
        var b = V;
        try {
          switch (b.tag) {
            case 0:
            case 11:
            case 15:
              var c = b.return;
              try {
                Qj(4, b);
              } catch (k) {
                W(b, c, k);
              }
              break;
            case 1:
              var d = b.stateNode;
              if ("function" === typeof d.componentDidMount) {
                var e = b.return;
                try {
                  d.componentDidMount();
                } catch (k) {
                  W(b, e, k);
                }
              }
              var f = b.return;
              try {
                Rj(b);
              } catch (k) {
                W(b, f, k);
              }
              break;
            case 5:
              var g = b.return;
              try {
                Rj(b);
              } catch (k) {
                W(b, g, k);
              }
          }
        } catch (k) {
          W(b, b.return, k);
        }
        if (b === a) {
          V = null;
          break;
        }
        var h = b.sibling;
        if (null !== h) {
          h.return = b.return;
          V = h;
          break;
        }
        V = b.return;
      }
    }
    var lk = Math.ceil;
    var mk = ua.ReactCurrentDispatcher;
    var nk = ua.ReactCurrentOwner;
    var ok = ua.ReactCurrentBatchConfig;
    var K = 0;
    var Q = null;
    var Y = null;
    var Z = 0;
    var fj = 0;
    var ej = Uf(0);
    var T = 0;
    var pk = null;
    var rh = 0;
    var qk = 0;
    var rk = 0;
    var sk = null;
    var tk = null;
    var fk = 0;
    var Gj = Infinity;
    var uk = null;
    var Oi = false;
    var Pi = null;
    var Ri = null;
    var vk = false;
    var wk = null;
    var xk = 0;
    var yk = 0;
    var zk = null;
    var Ak = -1;
    var Bk = 0;
    function R() {
      return 0 !== (K & 6) ? B() : -1 !== Ak ? Ak : Ak = B();
    }
    function yi(a) {
      if (0 === (a.mode & 1)) return 1;
      if (0 !== (K & 2) && 0 !== Z) return Z & -Z;
      if (null !== Kg.transition) return 0 === Bk && (Bk = yc()), Bk;
      a = C;
      if (0 !== a) return a;
      a = window.event;
      a = void 0 === a ? 16 : jd(a.type);
      return a;
    }
    function gi(a, b, c, d) {
      if (50 < yk) throw yk = 0, zk = null, Error(p(185));
      Ac(a, c, d);
      if (0 === (K & 2) || a !== Q) a === Q && (0 === (K & 2) && (qk |= c), 4 === T && Ck(a, Z)), Dk(a, d), 1 === c && 0 === K && 0 === (b.mode & 1) && (Gj = B() + 500, fg && jg());
    }
    function Dk(a, b) {
      var c = a.callbackNode;
      wc(a, b);
      var d = uc(a, a === Q ? Z : 0);
      if (0 === d) null !== c && bc(c), a.callbackNode = null, a.callbackPriority = 0;
      else if (b = d & -d, a.callbackPriority !== b) {
        null != c && bc(c);
        if (1 === b) 0 === a.tag ? ig(Ek.bind(null, a)) : hg(Ek.bind(null, a)), Jf(function() {
          0 === (K & 6) && jg();
        }), c = null;
        else {
          switch (Dc(d)) {
            case 1:
              c = fc;
              break;
            case 4:
              c = gc;
              break;
            case 16:
              c = hc;
              break;
            case 536870912:
              c = jc;
              break;
            default:
              c = hc;
          }
          c = Fk(c, Gk.bind(null, a));
        }
        a.callbackPriority = b;
        a.callbackNode = c;
      }
    }
    function Gk(a, b) {
      Ak = -1;
      Bk = 0;
      if (0 !== (K & 6)) throw Error(p(327));
      var c = a.callbackNode;
      if (Hk() && a.callbackNode !== c) return null;
      var d = uc(a, a === Q ? Z : 0);
      if (0 === d) return null;
      if (0 !== (d & 30) || 0 !== (d & a.expiredLanes) || b) b = Ik(a, d);
      else {
        b = d;
        var e = K;
        K |= 2;
        var f = Jk();
        if (Q !== a || Z !== b) uk = null, Gj = B() + 500, Kk(a, b);
        do
          try {
            Lk();
            break;
          } catch (h) {
            Mk(a, h);
          }
        while (1);
        $g();
        mk.current = f;
        K = e;
        null !== Y ? b = 0 : (Q = null, Z = 0, b = T);
      }
      if (0 !== b) {
        2 === b && (e = xc(a), 0 !== e && (d = e, b = Nk(a, e)));
        if (1 === b) throw c = pk, Kk(a, 0), Ck(a, d), Dk(a, B()), c;
        if (6 === b) Ck(a, d);
        else {
          e = a.current.alternate;
          if (0 === (d & 30) && !Ok(e) && (b = Ik(a, d), 2 === b && (f = xc(a), 0 !== f && (d = f, b = Nk(a, f))), 1 === b)) throw c = pk, Kk(a, 0), Ck(a, d), Dk(a, B()), c;
          a.finishedWork = e;
          a.finishedLanes = d;
          switch (b) {
            case 0:
            case 1:
              throw Error(p(345));
            case 2:
              Pk(a, tk, uk);
              break;
            case 3:
              Ck(a, d);
              if ((d & 130023424) === d && (b = fk + 500 - B(), 10 < b)) {
                if (0 !== uc(a, 0)) break;
                e = a.suspendedLanes;
                if ((e & d) !== d) {
                  R();
                  a.pingedLanes |= a.suspendedLanes & e;
                  break;
                }
                a.timeoutHandle = Ff(Pk.bind(null, a, tk, uk), b);
                break;
              }
              Pk(a, tk, uk);
              break;
            case 4:
              Ck(a, d);
              if ((d & 4194240) === d) break;
              b = a.eventTimes;
              for (e = -1; 0 < d; ) {
                var g = 31 - oc(d);
                f = 1 << g;
                g = b[g];
                g > e && (e = g);
                d &= ~f;
              }
              d = e;
              d = B() - d;
              d = (120 > d ? 120 : 480 > d ? 480 : 1080 > d ? 1080 : 1920 > d ? 1920 : 3e3 > d ? 3e3 : 4320 > d ? 4320 : 1960 * lk(d / 1960)) - d;
              if (10 < d) {
                a.timeoutHandle = Ff(Pk.bind(null, a, tk, uk), d);
                break;
              }
              Pk(a, tk, uk);
              break;
            case 5:
              Pk(a, tk, uk);
              break;
            default:
              throw Error(p(329));
          }
        }
      }
      Dk(a, B());
      return a.callbackNode === c ? Gk.bind(null, a) : null;
    }
    function Nk(a, b) {
      var c = sk;
      a.current.memoizedState.isDehydrated && (Kk(a, b).flags |= 256);
      a = Ik(a, b);
      2 !== a && (b = tk, tk = c, null !== b && Fj(b));
      return a;
    }
    function Fj(a) {
      null === tk ? tk = a : tk.push.apply(tk, a);
    }
    function Ok(a) {
      for (var b = a; ; ) {
        if (b.flags & 16384) {
          var c = b.updateQueue;
          if (null !== c && (c = c.stores, null !== c)) for (var d = 0; d < c.length; d++) {
            var e = c[d], f = e.getSnapshot;
            e = e.value;
            try {
              if (!He(f(), e)) return false;
            } catch (g) {
              return false;
            }
          }
        }
        c = b.child;
        if (b.subtreeFlags & 16384 && null !== c) c.return = b, b = c;
        else {
          if (b === a) break;
          for (; null === b.sibling; ) {
            if (null === b.return || b.return === a) return true;
            b = b.return;
          }
          b.sibling.return = b.return;
          b = b.sibling;
        }
      }
      return true;
    }
    function Ck(a, b) {
      b &= ~rk;
      b &= ~qk;
      a.suspendedLanes |= b;
      a.pingedLanes &= ~b;
      for (a = a.expirationTimes; 0 < b; ) {
        var c = 31 - oc(b), d = 1 << c;
        a[c] = -1;
        b &= ~d;
      }
    }
    function Ek(a) {
      if (0 !== (K & 6)) throw Error(p(327));
      Hk();
      var b = uc(a, 0);
      if (0 === (b & 1)) return Dk(a, B()), null;
      var c = Ik(a, b);
      if (0 !== a.tag && 2 === c) {
        var d = xc(a);
        0 !== d && (b = d, c = Nk(a, d));
      }
      if (1 === c) throw c = pk, Kk(a, 0), Ck(a, b), Dk(a, B()), c;
      if (6 === c) throw Error(p(345));
      a.finishedWork = a.current.alternate;
      a.finishedLanes = b;
      Pk(a, tk, uk);
      Dk(a, B());
      return null;
    }
    function Qk(a, b) {
      var c = K;
      K |= 1;
      try {
        return a(b);
      } finally {
        K = c, 0 === K && (Gj = B() + 500, fg && jg());
      }
    }
    function Rk(a) {
      null !== wk && 0 === wk.tag && 0 === (K & 6) && Hk();
      var b = K;
      K |= 1;
      var c = ok.transition, d = C;
      try {
        if (ok.transition = null, C = 1, a) return a();
      } finally {
        C = d, ok.transition = c, K = b, 0 === (K & 6) && jg();
      }
    }
    function Hj() {
      fj = ej.current;
      E(ej);
    }
    function Kk(a, b) {
      a.finishedWork = null;
      a.finishedLanes = 0;
      var c = a.timeoutHandle;
      -1 !== c && (a.timeoutHandle = -1, Gf(c));
      if (null !== Y) for (c = Y.return; null !== c; ) {
        var d = c;
        wg(d);
        switch (d.tag) {
          case 1:
            d = d.type.childContextTypes;
            null !== d && void 0 !== d && $f();
            break;
          case 3:
            zh();
            E(Wf);
            E(H);
            Eh();
            break;
          case 5:
            Bh(d);
            break;
          case 4:
            zh();
            break;
          case 13:
            E(L);
            break;
          case 19:
            E(L);
            break;
          case 10:
            ah(d.type._context);
            break;
          case 22:
          case 23:
            Hj();
        }
        c = c.return;
      }
      Q = a;
      Y = a = Pg(a.current, null);
      Z = fj = b;
      T = 0;
      pk = null;
      rk = qk = rh = 0;
      tk = sk = null;
      if (null !== fh) {
        for (b = 0; b < fh.length; b++) if (c = fh[b], d = c.interleaved, null !== d) {
          c.interleaved = null;
          var e = d.next, f = c.pending;
          if (null !== f) {
            var g = f.next;
            f.next = e;
            d.next = g;
          }
          c.pending = d;
        }
        fh = null;
      }
      return a;
    }
    function Mk(a, b) {
      do {
        var c = Y;
        try {
          $g();
          Fh.current = Rh;
          if (Ih) {
            for (var d = M.memoizedState; null !== d; ) {
              var e = d.queue;
              null !== e && (e.pending = null);
              d = d.next;
            }
            Ih = false;
          }
          Hh = 0;
          O = N = M = null;
          Jh = false;
          Kh = 0;
          nk.current = null;
          if (null === c || null === c.return) {
            T = 1;
            pk = b;
            Y = null;
            break;
          }
          a: {
            var f = a, g = c.return, h = c, k = b;
            b = Z;
            h.flags |= 32768;
            if (null !== k && "object" === typeof k && "function" === typeof k.then) {
              var l = k, m = h, q = m.tag;
              if (0 === (m.mode & 1) && (0 === q || 11 === q || 15 === q)) {
                var r = m.alternate;
                r ? (m.updateQueue = r.updateQueue, m.memoizedState = r.memoizedState, m.lanes = r.lanes) : (m.updateQueue = null, m.memoizedState = null);
              }
              var y = Ui(g);
              if (null !== y) {
                y.flags &= -257;
                Vi(y, g, h, f, b);
                y.mode & 1 && Si(f, l, b);
                b = y;
                k = l;
                var n = b.updateQueue;
                if (null === n) {
                  var t = /* @__PURE__ */ new Set();
                  t.add(k);
                  b.updateQueue = t;
                } else n.add(k);
                break a;
              } else {
                if (0 === (b & 1)) {
                  Si(f, l, b);
                  tj();
                  break a;
                }
                k = Error(p(426));
              }
            } else if (I && h.mode & 1) {
              var J = Ui(g);
              if (null !== J) {
                0 === (J.flags & 65536) && (J.flags |= 256);
                Vi(J, g, h, f, b);
                Jg(Ji(k, h));
                break a;
              }
            }
            f = k = Ji(k, h);
            4 !== T && (T = 2);
            null === sk ? sk = [f] : sk.push(f);
            f = g;
            do {
              switch (f.tag) {
                case 3:
                  f.flags |= 65536;
                  b &= -b;
                  f.lanes |= b;
                  var x = Ni(f, k, b);
                  ph(f, x);
                  break a;
                case 1:
                  h = k;
                  var w = f.type, u = f.stateNode;
                  if (0 === (f.flags & 128) && ("function" === typeof w.getDerivedStateFromError || null !== u && "function" === typeof u.componentDidCatch && (null === Ri || !Ri.has(u)))) {
                    f.flags |= 65536;
                    b &= -b;
                    f.lanes |= b;
                    var F = Qi(f, h, b);
                    ph(f, F);
                    break a;
                  }
              }
              f = f.return;
            } while (null !== f);
          }
          Sk(c);
        } catch (na) {
          b = na;
          Y === c && null !== c && (Y = c = c.return);
          continue;
        }
        break;
      } while (1);
    }
    function Jk() {
      var a = mk.current;
      mk.current = Rh;
      return null === a ? Rh : a;
    }
    function tj() {
      if (0 === T || 3 === T || 2 === T) T = 4;
      null === Q || 0 === (rh & 268435455) && 0 === (qk & 268435455) || Ck(Q, Z);
    }
    function Ik(a, b) {
      var c = K;
      K |= 2;
      var d = Jk();
      if (Q !== a || Z !== b) uk = null, Kk(a, b);
      do
        try {
          Tk();
          break;
        } catch (e) {
          Mk(a, e);
        }
      while (1);
      $g();
      K = c;
      mk.current = d;
      if (null !== Y) throw Error(p(261));
      Q = null;
      Z = 0;
      return T;
    }
    function Tk() {
      for (; null !== Y; ) Uk(Y);
    }
    function Lk() {
      for (; null !== Y && !cc(); ) Uk(Y);
    }
    function Uk(a) {
      var b = Vk(a.alternate, a, fj);
      a.memoizedProps = a.pendingProps;
      null === b ? Sk(a) : Y = b;
      nk.current = null;
    }
    function Sk(a) {
      var b = a;
      do {
        var c = b.alternate;
        a = b.return;
        if (0 === (b.flags & 32768)) {
          if (c = Ej(c, b, fj), null !== c) {
            Y = c;
            return;
          }
        } else {
          c = Ij(c, b);
          if (null !== c) {
            c.flags &= 32767;
            Y = c;
            return;
          }
          if (null !== a) a.flags |= 32768, a.subtreeFlags = 0, a.deletions = null;
          else {
            T = 6;
            Y = null;
            return;
          }
        }
        b = b.sibling;
        if (null !== b) {
          Y = b;
          return;
        }
        Y = b = a;
      } while (null !== b);
      0 === T && (T = 5);
    }
    function Pk(a, b, c) {
      var d = C, e = ok.transition;
      try {
        ok.transition = null, C = 1, Wk(a, b, c, d);
      } finally {
        ok.transition = e, C = d;
      }
      return null;
    }
    function Wk(a, b, c, d) {
      do
        Hk();
      while (null !== wk);
      if (0 !== (K & 6)) throw Error(p(327));
      c = a.finishedWork;
      var e = a.finishedLanes;
      if (null === c) return null;
      a.finishedWork = null;
      a.finishedLanes = 0;
      if (c === a.current) throw Error(p(177));
      a.callbackNode = null;
      a.callbackPriority = 0;
      var f = c.lanes | c.childLanes;
      Bc(a, f);
      a === Q && (Y = Q = null, Z = 0);
      0 === (c.subtreeFlags & 2064) && 0 === (c.flags & 2064) || vk || (vk = true, Fk(hc, function() {
        Hk();
        return null;
      }));
      f = 0 !== (c.flags & 15990);
      if (0 !== (c.subtreeFlags & 15990) || f) {
        f = ok.transition;
        ok.transition = null;
        var g = C;
        C = 1;
        var h = K;
        K |= 4;
        nk.current = null;
        Oj(a, c);
        dk(c, a);
        Oe(Df);
        dd = !!Cf;
        Df = Cf = null;
        a.current = c;
        hk(c, a, e);
        dc();
        K = h;
        C = g;
        ok.transition = f;
      } else a.current = c;
      vk && (vk = false, wk = a, xk = e);
      f = a.pendingLanes;
      0 === f && (Ri = null);
      mc(c.stateNode, d);
      Dk(a, B());
      if (null !== b) for (d = a.onRecoverableError, c = 0; c < b.length; c++) e = b[c], d(e.value, { componentStack: e.stack, digest: e.digest });
      if (Oi) throw Oi = false, a = Pi, Pi = null, a;
      0 !== (xk & 1) && 0 !== a.tag && Hk();
      f = a.pendingLanes;
      0 !== (f & 1) ? a === zk ? yk++ : (yk = 0, zk = a) : yk = 0;
      jg();
      return null;
    }
    function Hk() {
      if (null !== wk) {
        var a = Dc(xk), b = ok.transition, c = C;
        try {
          ok.transition = null;
          C = 16 > a ? 16 : a;
          if (null === wk) var d = false;
          else {
            a = wk;
            wk = null;
            xk = 0;
            if (0 !== (K & 6)) throw Error(p(331));
            var e = K;
            K |= 4;
            for (V = a.current; null !== V; ) {
              var f = V, g = f.child;
              if (0 !== (V.flags & 16)) {
                var h = f.deletions;
                if (null !== h) {
                  for (var k = 0; k < h.length; k++) {
                    var l = h[k];
                    for (V = l; null !== V; ) {
                      var m = V;
                      switch (m.tag) {
                        case 0:
                        case 11:
                        case 15:
                          Pj(8, m, f);
                      }
                      var q = m.child;
                      if (null !== q) q.return = m, V = q;
                      else for (; null !== V; ) {
                        m = V;
                        var r = m.sibling, y = m.return;
                        Sj(m);
                        if (m === l) {
                          V = null;
                          break;
                        }
                        if (null !== r) {
                          r.return = y;
                          V = r;
                          break;
                        }
                        V = y;
                      }
                    }
                  }
                  var n = f.alternate;
                  if (null !== n) {
                    var t = n.child;
                    if (null !== t) {
                      n.child = null;
                      do {
                        var J = t.sibling;
                        t.sibling = null;
                        t = J;
                      } while (null !== t);
                    }
                  }
                  V = f;
                }
              }
              if (0 !== (f.subtreeFlags & 2064) && null !== g) g.return = f, V = g;
              else b: for (; null !== V; ) {
                f = V;
                if (0 !== (f.flags & 2048)) switch (f.tag) {
                  case 0:
                  case 11:
                  case 15:
                    Pj(9, f, f.return);
                }
                var x = f.sibling;
                if (null !== x) {
                  x.return = f.return;
                  V = x;
                  break b;
                }
                V = f.return;
              }
            }
            var w = a.current;
            for (V = w; null !== V; ) {
              g = V;
              var u = g.child;
              if (0 !== (g.subtreeFlags & 2064) && null !== u) u.return = g, V = u;
              else b: for (g = w; null !== V; ) {
                h = V;
                if (0 !== (h.flags & 2048)) try {
                  switch (h.tag) {
                    case 0:
                    case 11:
                    case 15:
                      Qj(9, h);
                  }
                } catch (na) {
                  W(h, h.return, na);
                }
                if (h === g) {
                  V = null;
                  break b;
                }
                var F = h.sibling;
                if (null !== F) {
                  F.return = h.return;
                  V = F;
                  break b;
                }
                V = h.return;
              }
            }
            K = e;
            jg();
            if (lc && "function" === typeof lc.onPostCommitFiberRoot) try {
              lc.onPostCommitFiberRoot(kc, a);
            } catch (na) {
            }
            d = true;
          }
          return d;
        } finally {
          C = c, ok.transition = b;
        }
      }
      return false;
    }
    function Xk(a, b, c) {
      b = Ji(c, b);
      b = Ni(a, b, 1);
      a = nh(a, b, 1);
      b = R();
      null !== a && (Ac(a, 1, b), Dk(a, b));
    }
    function W(a, b, c) {
      if (3 === a.tag) Xk(a, a, c);
      else for (; null !== b; ) {
        if (3 === b.tag) {
          Xk(b, a, c);
          break;
        } else if (1 === b.tag) {
          var d = b.stateNode;
          if ("function" === typeof b.type.getDerivedStateFromError || "function" === typeof d.componentDidCatch && (null === Ri || !Ri.has(d))) {
            a = Ji(c, a);
            a = Qi(b, a, 1);
            b = nh(b, a, 1);
            a = R();
            null !== b && (Ac(b, 1, a), Dk(b, a));
            break;
          }
        }
        b = b.return;
      }
    }
    function Ti(a, b, c) {
      var d = a.pingCache;
      null !== d && d.delete(b);
      b = R();
      a.pingedLanes |= a.suspendedLanes & c;
      Q === a && (Z & c) === c && (4 === T || 3 === T && (Z & 130023424) === Z && 500 > B() - fk ? Kk(a, 0) : rk |= c);
      Dk(a, b);
    }
    function Yk(a, b) {
      0 === b && (0 === (a.mode & 1) ? b = 1 : (b = sc, sc <<= 1, 0 === (sc & 130023424) && (sc = 4194304)));
      var c = R();
      a = ih(a, b);
      null !== a && (Ac(a, b, c), Dk(a, c));
    }
    function uj(a) {
      var b = a.memoizedState, c = 0;
      null !== b && (c = b.retryLane);
      Yk(a, c);
    }
    function bk(a, b) {
      var c = 0;
      switch (a.tag) {
        case 13:
          var d = a.stateNode;
          var e = a.memoizedState;
          null !== e && (c = e.retryLane);
          break;
        case 19:
          d = a.stateNode;
          break;
        default:
          throw Error(p(314));
      }
      null !== d && d.delete(b);
      Yk(a, c);
    }
    var Vk;
    Vk = function(a, b, c) {
      if (null !== a) if (a.memoizedProps !== b.pendingProps || Wf.current) dh = true;
      else {
        if (0 === (a.lanes & c) && 0 === (b.flags & 128)) return dh = false, yj(a, b, c);
        dh = 0 !== (a.flags & 131072) ? true : false;
      }
      else dh = false, I && 0 !== (b.flags & 1048576) && ug(b, ng, b.index);
      b.lanes = 0;
      switch (b.tag) {
        case 2:
          var d = b.type;
          ij(a, b);
          a = b.pendingProps;
          var e = Yf(b, H.current);
          ch(b, c);
          e = Nh(null, b, d, a, e, c);
          var f = Sh();
          b.flags |= 1;
          "object" === typeof e && null !== e && "function" === typeof e.render && void 0 === e.$$typeof ? (b.tag = 1, b.memoizedState = null, b.updateQueue = null, Zf(d) ? (f = true, cg(b)) : f = false, b.memoizedState = null !== e.state && void 0 !== e.state ? e.state : null, kh(b), e.updater = Ei, b.stateNode = e, e._reactInternals = b, Ii(b, d, a, c), b = jj(null, b, d, true, f, c)) : (b.tag = 0, I && f && vg(b), Xi(null, b, e, c), b = b.child);
          return b;
        case 16:
          d = b.elementType;
          a: {
            ij(a, b);
            a = b.pendingProps;
            e = d._init;
            d = e(d._payload);
            b.type = d;
            e = b.tag = Zk(d);
            a = Ci(d, a);
            switch (e) {
              case 0:
                b = cj(null, b, d, a, c);
                break a;
              case 1:
                b = hj(null, b, d, a, c);
                break a;
              case 11:
                b = Yi(null, b, d, a, c);
                break a;
              case 14:
                b = $i(null, b, d, Ci(d.type, a), c);
                break a;
            }
            throw Error(p(
              306,
              d,
              ""
            ));
          }
          return b;
        case 0:
          return d = b.type, e = b.pendingProps, e = b.elementType === d ? e : Ci(d, e), cj(a, b, d, e, c);
        case 1:
          return d = b.type, e = b.pendingProps, e = b.elementType === d ? e : Ci(d, e), hj(a, b, d, e, c);
        case 3:
          a: {
            kj(b);
            if (null === a) throw Error(p(387));
            d = b.pendingProps;
            f = b.memoizedState;
            e = f.element;
            lh(a, b);
            qh(b, d, null, c);
            var g = b.memoizedState;
            d = g.element;
            if (f.isDehydrated) if (f = { element: d, isDehydrated: false, cache: g.cache, pendingSuspenseBoundaries: g.pendingSuspenseBoundaries, transitions: g.transitions }, b.updateQueue.baseState = f, b.memoizedState = f, b.flags & 256) {
              e = Ji(Error(p(423)), b);
              b = lj(a, b, d, c, e);
              break a;
            } else if (d !== e) {
              e = Ji(Error(p(424)), b);
              b = lj(a, b, d, c, e);
              break a;
            } else for (yg = Lf(b.stateNode.containerInfo.firstChild), xg = b, I = true, zg = null, c = Vg(b, null, d, c), b.child = c; c; ) c.flags = c.flags & -3 | 4096, c = c.sibling;
            else {
              Ig();
              if (d === e) {
                b = Zi(a, b, c);
                break a;
              }
              Xi(a, b, d, c);
            }
            b = b.child;
          }
          return b;
        case 5:
          return Ah(b), null === a && Eg(b), d = b.type, e = b.pendingProps, f = null !== a ? a.memoizedProps : null, g = e.children, Ef(d, e) ? g = null : null !== f && Ef(d, f) && (b.flags |= 32), gj(a, b), Xi(a, b, g, c), b.child;
        case 6:
          return null === a && Eg(b), null;
        case 13:
          return oj(a, b, c);
        case 4:
          return yh(b, b.stateNode.containerInfo), d = b.pendingProps, null === a ? b.child = Ug(b, null, d, c) : Xi(a, b, d, c), b.child;
        case 11:
          return d = b.type, e = b.pendingProps, e = b.elementType === d ? e : Ci(d, e), Yi(a, b, d, e, c);
        case 7:
          return Xi(a, b, b.pendingProps, c), b.child;
        case 8:
          return Xi(a, b, b.pendingProps.children, c), b.child;
        case 12:
          return Xi(a, b, b.pendingProps.children, c), b.child;
        case 10:
          a: {
            d = b.type._context;
            e = b.pendingProps;
            f = b.memoizedProps;
            g = e.value;
            G(Wg, d._currentValue);
            d._currentValue = g;
            if (null !== f) if (He(f.value, g)) {
              if (f.children === e.children && !Wf.current) {
                b = Zi(a, b, c);
                break a;
              }
            } else for (f = b.child, null !== f && (f.return = b); null !== f; ) {
              var h = f.dependencies;
              if (null !== h) {
                g = f.child;
                for (var k = h.firstContext; null !== k; ) {
                  if (k.context === d) {
                    if (1 === f.tag) {
                      k = mh(-1, c & -c);
                      k.tag = 2;
                      var l = f.updateQueue;
                      if (null !== l) {
                        l = l.shared;
                        var m = l.pending;
                        null === m ? k.next = k : (k.next = m.next, m.next = k);
                        l.pending = k;
                      }
                    }
                    f.lanes |= c;
                    k = f.alternate;
                    null !== k && (k.lanes |= c);
                    bh(
                      f.return,
                      c,
                      b
                    );
                    h.lanes |= c;
                    break;
                  }
                  k = k.next;
                }
              } else if (10 === f.tag) g = f.type === b.type ? null : f.child;
              else if (18 === f.tag) {
                g = f.return;
                if (null === g) throw Error(p(341));
                g.lanes |= c;
                h = g.alternate;
                null !== h && (h.lanes |= c);
                bh(g, c, b);
                g = f.sibling;
              } else g = f.child;
              if (null !== g) g.return = f;
              else for (g = f; null !== g; ) {
                if (g === b) {
                  g = null;
                  break;
                }
                f = g.sibling;
                if (null !== f) {
                  f.return = g.return;
                  g = f;
                  break;
                }
                g = g.return;
              }
              f = g;
            }
            Xi(a, b, e.children, c);
            b = b.child;
          }
          return b;
        case 9:
          return e = b.type, d = b.pendingProps.children, ch(b, c), e = eh(e), d = d(e), b.flags |= 1, Xi(a, b, d, c), b.child;
        case 14:
          return d = b.type, e = Ci(d, b.pendingProps), e = Ci(d.type, e), $i(a, b, d, e, c);
        case 15:
          return bj(a, b, b.type, b.pendingProps, c);
        case 17:
          return d = b.type, e = b.pendingProps, e = b.elementType === d ? e : Ci(d, e), ij(a, b), b.tag = 1, Zf(d) ? (a = true, cg(b)) : a = false, ch(b, c), Gi(b, d, e), Ii(b, d, e, c), jj(null, b, d, true, a, c);
        case 19:
          return xj(a, b, c);
        case 22:
          return dj(a, b, c);
      }
      throw Error(p(156, b.tag));
    };
    function Fk(a, b) {
      return ac(a, b);
    }
    function $k(a, b, c, d) {
      this.tag = a;
      this.key = c;
      this.sibling = this.child = this.return = this.stateNode = this.type = this.elementType = null;
      this.index = 0;
      this.ref = null;
      this.pendingProps = b;
      this.dependencies = this.memoizedState = this.updateQueue = this.memoizedProps = null;
      this.mode = d;
      this.subtreeFlags = this.flags = 0;
      this.deletions = null;
      this.childLanes = this.lanes = 0;
      this.alternate = null;
    }
    function Bg(a, b, c, d) {
      return new $k(a, b, c, d);
    }
    function aj(a) {
      a = a.prototype;
      return !(!a || !a.isReactComponent);
    }
    function Zk(a) {
      if ("function" === typeof a) return aj(a) ? 1 : 0;
      if (void 0 !== a && null !== a) {
        a = a.$$typeof;
        if (a === Da) return 11;
        if (a === Ga) return 14;
      }
      return 2;
    }
    function Pg(a, b) {
      var c = a.alternate;
      null === c ? (c = Bg(a.tag, b, a.key, a.mode), c.elementType = a.elementType, c.type = a.type, c.stateNode = a.stateNode, c.alternate = a, a.alternate = c) : (c.pendingProps = b, c.type = a.type, c.flags = 0, c.subtreeFlags = 0, c.deletions = null);
      c.flags = a.flags & 14680064;
      c.childLanes = a.childLanes;
      c.lanes = a.lanes;
      c.child = a.child;
      c.memoizedProps = a.memoizedProps;
      c.memoizedState = a.memoizedState;
      c.updateQueue = a.updateQueue;
      b = a.dependencies;
      c.dependencies = null === b ? null : { lanes: b.lanes, firstContext: b.firstContext };
      c.sibling = a.sibling;
      c.index = a.index;
      c.ref = a.ref;
      return c;
    }
    function Rg(a, b, c, d, e, f) {
      var g = 2;
      d = a;
      if ("function" === typeof a) aj(a) && (g = 1);
      else if ("string" === typeof a) g = 5;
      else a: switch (a) {
        case ya:
          return Tg(c.children, e, f, b);
        case za:
          g = 8;
          e |= 8;
          break;
        case Aa:
          return a = Bg(12, c, b, e | 2), a.elementType = Aa, a.lanes = f, a;
        case Ea:
          return a = Bg(13, c, b, e), a.elementType = Ea, a.lanes = f, a;
        case Fa:
          return a = Bg(19, c, b, e), a.elementType = Fa, a.lanes = f, a;
        case Ia:
          return pj(c, e, f, b);
        default:
          if ("object" === typeof a && null !== a) switch (a.$$typeof) {
            case Ba:
              g = 10;
              break a;
            case Ca:
              g = 9;
              break a;
            case Da:
              g = 11;
              break a;
            case Ga:
              g = 14;
              break a;
            case Ha:
              g = 16;
              d = null;
              break a;
          }
          throw Error(p(130, null == a ? a : typeof a, ""));
      }
      b = Bg(g, c, b, e);
      b.elementType = a;
      b.type = d;
      b.lanes = f;
      return b;
    }
    function Tg(a, b, c, d) {
      a = Bg(7, a, d, b);
      a.lanes = c;
      return a;
    }
    function pj(a, b, c, d) {
      a = Bg(22, a, d, b);
      a.elementType = Ia;
      a.lanes = c;
      a.stateNode = { isHidden: false };
      return a;
    }
    function Qg(a, b, c) {
      a = Bg(6, a, null, b);
      a.lanes = c;
      return a;
    }
    function Sg(a, b, c) {
      b = Bg(4, null !== a.children ? a.children : [], a.key, b);
      b.lanes = c;
      b.stateNode = { containerInfo: a.containerInfo, pendingChildren: null, implementation: a.implementation };
      return b;
    }
    function al(a, b, c, d, e) {
      this.tag = b;
      this.containerInfo = a;
      this.finishedWork = this.pingCache = this.current = this.pendingChildren = null;
      this.timeoutHandle = -1;
      this.callbackNode = this.pendingContext = this.context = null;
      this.callbackPriority = 0;
      this.eventTimes = zc(0);
      this.expirationTimes = zc(-1);
      this.entangledLanes = this.finishedLanes = this.mutableReadLanes = this.expiredLanes = this.pingedLanes = this.suspendedLanes = this.pendingLanes = 0;
      this.entanglements = zc(0);
      this.identifierPrefix = d;
      this.onRecoverableError = e;
      this.mutableSourceEagerHydrationData = null;
    }
    function bl(a, b, c, d, e, f, g, h, k) {
      a = new al(a, b, c, h, k);
      1 === b ? (b = 1, true === f && (b |= 8)) : b = 0;
      f = Bg(3, null, null, b);
      a.current = f;
      f.stateNode = a;
      f.memoizedState = { element: d, isDehydrated: c, cache: null, transitions: null, pendingSuspenseBoundaries: null };
      kh(f);
      return a;
    }
    function cl(a, b, c) {
      var d = 3 < arguments.length && void 0 !== arguments[3] ? arguments[3] : null;
      return { $$typeof: wa, key: null == d ? null : "" + d, children: a, containerInfo: b, implementation: c };
    }
    function dl(a) {
      if (!a) return Vf;
      a = a._reactInternals;
      a: {
        if (Vb(a) !== a || 1 !== a.tag) throw Error(p(170));
        var b = a;
        do {
          switch (b.tag) {
            case 3:
              b = b.stateNode.context;
              break a;
            case 1:
              if (Zf(b.type)) {
                b = b.stateNode.__reactInternalMemoizedMergedChildContext;
                break a;
              }
          }
          b = b.return;
        } while (null !== b);
        throw Error(p(171));
      }
      if (1 === a.tag) {
        var c = a.type;
        if (Zf(c)) return bg(a, c, b);
      }
      return b;
    }
    function el(a, b, c, d, e, f, g, h, k) {
      a = bl(c, d, true, a, e, f, g, h, k);
      a.context = dl(null);
      c = a.current;
      d = R();
      e = yi(c);
      f = mh(d, e);
      f.callback = void 0 !== b && null !== b ? b : null;
      nh(c, f, e);
      a.current.lanes = e;
      Ac(a, e, d);
      Dk(a, d);
      return a;
    }
    function fl(a, b, c, d) {
      var e = b.current, f = R(), g = yi(e);
      c = dl(c);
      null === b.context ? b.context = c : b.pendingContext = c;
      b = mh(f, g);
      b.payload = { element: a };
      d = void 0 === d ? null : d;
      null !== d && (b.callback = d);
      a = nh(e, b, g);
      null !== a && (gi(a, e, g, f), oh(a, e, g));
      return g;
    }
    function gl(a) {
      a = a.current;
      if (!a.child) return null;
      switch (a.child.tag) {
        case 5:
          return a.child.stateNode;
        default:
          return a.child.stateNode;
      }
    }
    function hl(a, b) {
      a = a.memoizedState;
      if (null !== a && null !== a.dehydrated) {
        var c = a.retryLane;
        a.retryLane = 0 !== c && c < b ? c : b;
      }
    }
    function il(a, b) {
      hl(a, b);
      (a = a.alternate) && hl(a, b);
    }
    function jl() {
      return null;
    }
    var kl = "function" === typeof reportError ? reportError : function(a) {
      console.error(a);
    };
    function ll(a) {
      this._internalRoot = a;
    }
    ml.prototype.render = ll.prototype.render = function(a) {
      var b = this._internalRoot;
      if (null === b) throw Error(p(409));
      fl(a, b, null, null);
    };
    ml.prototype.unmount = ll.prototype.unmount = function() {
      var a = this._internalRoot;
      if (null !== a) {
        this._internalRoot = null;
        var b = a.containerInfo;
        Rk(function() {
          fl(null, a, null, null);
        });
        b[uf] = null;
      }
    };
    function ml(a) {
      this._internalRoot = a;
    }
    ml.prototype.unstable_scheduleHydration = function(a) {
      if (a) {
        var b = Hc();
        a = { blockedOn: null, target: a, priority: b };
        for (var c = 0; c < Qc.length && 0 !== b && b < Qc[c].priority; c++) ;
        Qc.splice(c, 0, a);
        0 === c && Vc(a);
      }
    };
    function nl(a) {
      return !(!a || 1 !== a.nodeType && 9 !== a.nodeType && 11 !== a.nodeType);
    }
    function ol(a) {
      return !(!a || 1 !== a.nodeType && 9 !== a.nodeType && 11 !== a.nodeType && (8 !== a.nodeType || " react-mount-point-unstable " !== a.nodeValue));
    }
    function pl() {
    }
    function ql(a, b, c, d, e) {
      if (e) {
        if ("function" === typeof d) {
          var f = d;
          d = function() {
            var a2 = gl(g);
            f.call(a2);
          };
        }
        var g = el(b, d, a, 0, null, false, false, "", pl);
        a._reactRootContainer = g;
        a[uf] = g.current;
        sf(8 === a.nodeType ? a.parentNode : a);
        Rk();
        return g;
      }
      for (; e = a.lastChild; ) a.removeChild(e);
      if ("function" === typeof d) {
        var h = d;
        d = function() {
          var a2 = gl(k);
          h.call(a2);
        };
      }
      var k = bl(a, 0, false, null, null, false, false, "", pl);
      a._reactRootContainer = k;
      a[uf] = k.current;
      sf(8 === a.nodeType ? a.parentNode : a);
      Rk(function() {
        fl(b, k, c, d);
      });
      return k;
    }
    function rl(a, b, c, d, e) {
      var f = c._reactRootContainer;
      if (f) {
        var g = f;
        if ("function" === typeof e) {
          var h = e;
          e = function() {
            var a2 = gl(g);
            h.call(a2);
          };
        }
        fl(b, g, a, e);
      } else g = ql(c, b, a, e, d);
      return gl(g);
    }
    Ec = function(a) {
      switch (a.tag) {
        case 3:
          var b = a.stateNode;
          if (b.current.memoizedState.isDehydrated) {
            var c = tc(b.pendingLanes);
            0 !== c && (Cc(b, c | 1), Dk(b, B()), 0 === (K & 6) && (Gj = B() + 500, jg()));
          }
          break;
        case 13:
          Rk(function() {
            var b2 = ih(a, 1);
            if (null !== b2) {
              var c2 = R();
              gi(b2, a, 1, c2);
            }
          }), il(a, 1);
      }
    };
    Fc = function(a) {
      if (13 === a.tag) {
        var b = ih(a, 134217728);
        if (null !== b) {
          var c = R();
          gi(b, a, 134217728, c);
        }
        il(a, 134217728);
      }
    };
    Gc = function(a) {
      if (13 === a.tag) {
        var b = yi(a), c = ih(a, b);
        if (null !== c) {
          var d = R();
          gi(c, a, b, d);
        }
        il(a, b);
      }
    };
    Hc = function() {
      return C;
    };
    Ic = function(a, b) {
      var c = C;
      try {
        return C = a, b();
      } finally {
        C = c;
      }
    };
    yb = function(a, b, c) {
      switch (b) {
        case "input":
          bb(a, c);
          b = c.name;
          if ("radio" === c.type && null != b) {
            for (c = a; c.parentNode; ) c = c.parentNode;
            c = c.querySelectorAll("input[name=" + JSON.stringify("" + b) + '][type="radio"]');
            for (b = 0; b < c.length; b++) {
              var d = c[b];
              if (d !== a && d.form === a.form) {
                var e = Db(d);
                if (!e) throw Error(p(90));
                Wa(d);
                bb(d, e);
              }
            }
          }
          break;
        case "textarea":
          ib(a, c);
          break;
        case "select":
          b = c.value, null != b && fb(a, !!c.multiple, b, false);
      }
    };
    Gb = Qk;
    Hb = Rk;
    var sl = { usingClientEntryPoint: false, Events: [Cb, ue, Db, Eb, Fb, Qk] };
    var tl = { findFiberByHostInstance: Wc, bundleType: 0, version: "18.3.1", rendererPackageName: "react-dom" };
    var ul = { bundleType: tl.bundleType, version: tl.version, rendererPackageName: tl.rendererPackageName, rendererConfig: tl.rendererConfig, overrideHookState: null, overrideHookStateDeletePath: null, overrideHookStateRenamePath: null, overrideProps: null, overridePropsDeletePath: null, overridePropsRenamePath: null, setErrorHandler: null, setSuspenseHandler: null, scheduleUpdate: null, currentDispatcherRef: ua.ReactCurrentDispatcher, findHostInstanceByFiber: function(a) {
      a = Zb(a);
      return null === a ? null : a.stateNode;
    }, findFiberByHostInstance: tl.findFiberByHostInstance || jl, findHostInstancesForRefresh: null, scheduleRefresh: null, scheduleRoot: null, setRefreshHandler: null, getCurrentFiber: null, reconcilerVersion: "18.3.1-next-f1338f8080-20240426" };
    if ("undefined" !== typeof __REACT_DEVTOOLS_GLOBAL_HOOK__) {
      vl = __REACT_DEVTOOLS_GLOBAL_HOOK__;
      if (!vl.isDisabled && vl.supportsFiber) try {
        kc = vl.inject(ul), lc = vl;
      } catch (a) {
      }
    }
    var vl;
    exports.__SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED = sl;
    exports.createPortal = function(a, b) {
      var c = 2 < arguments.length && void 0 !== arguments[2] ? arguments[2] : null;
      if (!nl(b)) throw Error(p(200));
      return cl(a, b, null, c);
    };
    exports.createRoot = function(a, b) {
      if (!nl(a)) throw Error(p(299));
      var c = false, d = "", e = kl;
      null !== b && void 0 !== b && (true === b.unstable_strictMode && (c = true), void 0 !== b.identifierPrefix && (d = b.identifierPrefix), void 0 !== b.onRecoverableError && (e = b.onRecoverableError));
      b = bl(a, 1, false, null, null, c, false, d, e);
      a[uf] = b.current;
      sf(8 === a.nodeType ? a.parentNode : a);
      return new ll(b);
    };
    exports.findDOMNode = function(a) {
      if (null == a) return null;
      if (1 === a.nodeType) return a;
      var b = a._reactInternals;
      if (void 0 === b) {
        if ("function" === typeof a.render) throw Error(p(188));
        a = Object.keys(a).join(",");
        throw Error(p(268, a));
      }
      a = Zb(b);
      a = null === a ? null : a.stateNode;
      return a;
    };
    exports.flushSync = function(a) {
      return Rk(a);
    };
    exports.hydrate = function(a, b, c) {
      if (!ol(b)) throw Error(p(200));
      return rl(null, a, b, true, c);
    };
    exports.hydrateRoot = function(a, b, c) {
      if (!nl(a)) throw Error(p(405));
      var d = null != c && c.hydratedSources || null, e = false, f = "", g = kl;
      null !== c && void 0 !== c && (true === c.unstable_strictMode && (e = true), void 0 !== c.identifierPrefix && (f = c.identifierPrefix), void 0 !== c.onRecoverableError && (g = c.onRecoverableError));
      b = el(b, null, a, 1, null != c ? c : null, e, false, f, g);
      a[uf] = b.current;
      sf(a);
      if (d) for (a = 0; a < d.length; a++) c = d[a], e = c._getVersion, e = e(c._source), null == b.mutableSourceEagerHydrationData ? b.mutableSourceEagerHydrationData = [c, e] : b.mutableSourceEagerHydrationData.push(
        c,
        e
      );
      return new ml(b);
    };
    exports.render = function(a, b, c) {
      if (!ol(b)) throw Error(p(200));
      return rl(null, a, b, false, c);
    };
    exports.unmountComponentAtNode = function(a) {
      if (!ol(a)) throw Error(p(40));
      return a._reactRootContainer ? (Rk(function() {
        rl(null, null, a, false, function() {
          a._reactRootContainer = null;
          a[uf] = null;
        });
      }), true) : false;
    };
    exports.unstable_batchedUpdates = Qk;
    exports.unstable_renderSubtreeIntoContainer = function(a, b, c, d) {
      if (!ol(c)) throw Error(p(200));
      if (null == a || void 0 === a._reactInternals) throw Error(p(38));
      return rl(a, b, c, false, d);
    };
    exports.version = "18.3.1-next-f1338f8080-20240426";
  }
});

// node_modules/react-dom/index.js
var require_react_dom = __commonJS({
  "node_modules/react-dom/index.js"(exports, module) {
    "use strict";
    function checkDCE() {
      if (typeof __REACT_DEVTOOLS_GLOBAL_HOOK__ === "undefined" || typeof __REACT_DEVTOOLS_GLOBAL_HOOK__.checkDCE !== "function") {
        return;
      }
      if (false) {
        throw new Error("^_^");
      }
      try {
        __REACT_DEVTOOLS_GLOBAL_HOOK__.checkDCE(checkDCE);
      } catch (err) {
        console.error(err);
      }
    }
    if (true) {
      checkDCE();
      module.exports = require_react_dom_production_min();
    } else {
      module.exports = null;
    }
  }
});

// node_modules/react-dom/client.js
var require_client = __commonJS({
  "node_modules/react-dom/client.js"(exports) {
    "use strict";
    var m = require_react_dom();
    if (true) {
      exports.createRoot = m.createRoot;
      exports.hydrateRoot = m.hydrateRoot;
    } else {
      i = m.__SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED;
      exports.createRoot = function(c, o) {
        i.usingClientEntryPoint = true;
        try {
          return m.createRoot(c, o);
        } finally {
          i.usingClientEntryPoint = false;
        }
      };
      exports.hydrateRoot = function(c, h, o) {
        i.usingClientEntryPoint = true;
        try {
          return m.hydrateRoot(c, h, o);
        } finally {
          i.usingClientEntryPoint = false;
        }
      };
    }
    var i;
  }
});

// node_modules/react/cjs/react-jsx-runtime.production.min.js
var require_react_jsx_runtime_production_min = __commonJS({
  "node_modules/react/cjs/react-jsx-runtime.production.min.js"(exports) {
    "use strict";
    var f = require_react();
    var k = Symbol.for("react.element");
    var l = Symbol.for("react.fragment");
    var m = Object.prototype.hasOwnProperty;
    var n = f.__SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED.ReactCurrentOwner;
    var p = { key: true, ref: true, __self: true, __source: true };
    function q(c, a, g) {
      var b, d = {}, e = null, h = null;
      void 0 !== g && (e = "" + g);
      void 0 !== a.key && (e = "" + a.key);
      void 0 !== a.ref && (h = a.ref);
      for (b in a) m.call(a, b) && !p.hasOwnProperty(b) && (d[b] = a[b]);
      if (c && c.defaultProps) for (b in a = c.defaultProps, a) void 0 === d[b] && (d[b] = a[b]);
      return { $$typeof: k, type: c, key: e, ref: h, props: d, _owner: n.current };
    }
    exports.Fragment = l;
    exports.jsx = q;
    exports.jsxs = q;
  }
});

// node_modules/react/jsx-runtime.js
var require_jsx_runtime = __commonJS({
  "node_modules/react/jsx-runtime.js"(exports, module) {
    "use strict";
    if (true) {
      module.exports = require_react_jsx_runtime_production_min();
    } else {
      module.exports = null;
    }
  }
});

// src/index.tsx
var import_client = __toESM(require_client(), 1);

// src/App.tsx
var import_react9 = __toESM(require_react(), 1);

// src/accessibility.ts
var FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  'input:not([disabled]):not([type="hidden"])',
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[contenteditable="true"]',
  '[tabindex]:not([tabindex="-1"])'
].join(",");
function focusableWithin(container) {
  return Array.from(container.querySelectorAll(FOCUSABLE_SELECTOR)).filter(
    (element) => element.offsetParent !== null || element === document.activeElement
  );
}
function createFocusTrap(container) {
  return {
    onKeyDown(event) {
      if (event.key !== "Tab") return;
      const items = focusableWithin(container);
      if (items.length === 0) {
        event.preventDefault();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      if (!first || !last) return;
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || !container.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !container.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }
  };
}
function focusFirst(container) {
  const target = container.querySelector("[data-autofocus]") ?? focusableWithin(container)[0] ?? container;
  if (target === container) {
    container.setAttribute("tabindex", "-1");
  }
  target.focus({ preventScroll: false });
}
var liveRegion = null;
function bindLiveRegion(element) {
  liveRegion = element;
}
function announce(message) {
  if (!liveRegion) return;
  liveRegion.textContent = "";
  window.setTimeout(() => {
    if (liveRegion) liveRegion.textContent = message;
  }, 30);
}

// src/Conversation.tsx
var import_react3 = __toESM(require_react(), 1);

// src/cards/Progress.tsx
var import_react = __toESM(require_react(), 1);

// src/labels.ts
var RUN_STATUS_LABEL = {
  queued: "排队中",
  running: "进行中",
  awaiting_approval: "等待授权",
  waiting_dependency: "等待依赖",
  paused: "已暂停",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
  needs_reconciliation: "待核验"
};
var RISK_LABEL = {
  R0: "R0 只读",
  R1: "R1 本地写入",
  R2: "R2 外发/计费",
  R3: "R3 系统权限"
};
var DECISION_LABEL = {
  approve_once: "已批准（仅本次）",
  approve_always: "已批准（持续）",
  deny: "已拒绝"
};
function formatWindow(start, end) {
  const formatter = new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  });
  const parse = (value) => {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  };
  const from = parse(start);
  const to = parse(end);
  if (!from || !to) return `${start} 至 ${end}`;
  return `${formatter.format(from)} 至 ${formatter.format(to)}`;
}
function scopeText(scope) {
  const parts = [];
  const pick = (key, label) => {
    const value = scope[key];
    if (typeof value === "string" && value) parts.push(`${label} ${value}`);
  };
  pick("bookId", "作品");
  pick("chapterId", "章节");
  pick("accountId", "账号");
  pick("remoteBookId", "远端书");
  const roots = scope.rootIds;
  if (Array.isArray(roots) && roots.length > 0) parts.push(`目录 ${roots.join("、")}`);
  const providers = scope.providerIds;
  if (Array.isArray(providers) && providers.length > 0) parts.push(`供应商 ${providers.join("、")}`);
  return parts.length > 0 ? parts.join(" · ") : "工作区范围";
}

// src/cards/Progress.tsx
var import_jsx_runtime = __toESM(require_jsx_runtime(), 1);
function ProgressCard({
  card,
  store,
  state
}) {
  const [amendOpen, setAmendOpen] = (0, import_react.useState)(false);
  const [amendment, setAmendment] = (0, import_react.useState)("");
  const run = state.activeRun.run?.runId === card.runId ? state.activeRun.run : null;
  const status = run?.status ?? card.status;
  const busy = state.controllingRun;
  return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("section", { className: "wb-card wb-card-progress", "data-card": "progress", "data-run-id": card.runId, children: [
    /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("header", { className: "wb-card-head", children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("h3", { children: "任务进度" }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "wb-pill", "data-status": status, children: RUN_STATUS_LABEL[status] })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("dl", { className: "wb-kv", children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("dt", { children: "作品" }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("dd", { children: card.bookTitle }),
      card.chapterLabel ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)(import_jsx_runtime.Fragment, { children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("dt", { children: "章节" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("dd", { children: card.chapterLabel })
      ] }) : null,
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("dt", { children: "阶段" }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("dd", { children: run?.phase ?? card.stage })
    ] }),
    card.recentResult ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", { className: "wb-card-note", children: card.recentResult }) : null,
    /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "wb-card-actions", children: [
      status === "running" && card.cancellable ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "pause-run",
          disabled: busy,
          onClick: () => void store.controlRun("pause"),
          children: "暂停"
        }
      ) : null,
      status === "paused" ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "resume-run",
          disabled: busy,
          onClick: () => void store.controlRun("resume"),
          children: "继续"
        }
      ) : null,
      card.cancellable && status !== "completed" && status !== "cancelled" ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small wb-btn-danger",
          "data-action": "cancel-run",
          disabled: busy,
          onClick: () => void store.controlRun("cancel"),
          children: "取消"
        }
      ) : null,
      card.amendable && status !== "completed" && status !== "cancelled" ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "amend-run",
          "aria-expanded": amendOpen,
          onClick: () => setAmendOpen((value) => !value),
          children: "改令"
        }
      ) : null
    ] }),
    amendOpen ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)(
      "form",
      {
        className: "wb-inline-form",
        onSubmit: (event) => {
          event.preventDefault();
          if (!amendment.trim()) return;
          void store.controlRun("amend", amendment.trim());
          setAmendment("");
          setAmendOpen(false);
        },
        children: [
          /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("label", { children: [
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { children: "新的指令" }),
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
              "input",
              {
                value: amendment,
                onChange: (event) => setAmendment(event.target.value),
                placeholder: "例如：先改第二段，保留线索",
                "data-field": "amendment"
              }
            )
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", { type: "submit", className: "wb-btn wb-btn-small wb-btn-primary", disabled: busy, children: "提交改令" })
        ]
      }
    ) : null
  ] });
}

// src/cards/Approval.tsx
var import_jsx_runtime2 = __toESM(require_jsx_runtime(), 1);
function ApprovalCard({
  card,
  store,
  state
}) {
  const live = state.approvals[card.approvalId];
  const status = live?.status ?? card.status;
  const decision = live?.decision ?? card.decision;
  const busy = state.approvingApprovalId === card.approvalId;
  const pending = status === "pending";
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
    "section",
    {
      className: "wb-card wb-card-approval",
      "data-card": "approval",
      "data-approval-id": card.approvalId,
      role: "alert",
      "aria-live": "assertive",
      children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("header", { className: "wb-card-head", children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("h3", { children: "需要你的授权" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: "wb-pill wb-pill-risk", children: RISK_LABEL[card.risk] })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: "wb-card-title", children: card.operation }),
        card.preview && card.preview !== card.operation ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("pre", { className: "wb-card-preview", "data-approval-preview": true, children: card.preview }) : null,
        /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("dl", { className: "wb-kv", children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("dt", { children: "范围" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("dd", { children: card.scope }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("dt", { children: "发往" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("dd", { children: card.destination }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("dt", { children: "预算" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("dd", { children: card.budget ?? "本次无额外费用" })
        ] }),
        pending ? /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: "wb-card-actions", children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
            "button",
            {
              type: "button",
              className: "wb-btn wb-btn-small wb-btn-primary",
              "data-action": "approve-once",
              disabled: busy,
              onClick: () => void store.decideApproval(card.approvalId, "approve_once", "once"),
              children: "仅本次允许"
            }
          ),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
            "button",
            {
              type: "button",
              className: "wb-btn wb-btn-small",
              "data-action": "approve-always",
              disabled: busy,
              onClick: () => void store.decideApproval(card.approvalId, "approve_always", "book"),
              children: "此作品以后允许"
            }
          ),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
            "button",
            {
              type: "button",
              className: "wb-btn wb-btn-small wb-btn-danger",
              "data-action": "deny",
              disabled: busy,
              onClick: () => void store.decideApproval(card.approvalId, "deny", "once"),
              children: "拒绝"
            }
          )
        ] }) : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: "wb-card-note", "data-approval-status": "resolved", children: decision ? DECISION_LABEL[decision] : "已处理" }),
        card.expiresAt ? /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("p", { className: "wb-muted wb-small", children: [
          "有效期至 ",
          card.expiresAt
        ] }) : null
      ]
    }
  );
}

// src/cards/Confirm.tsx
var import_react2 = __toESM(require_react(), 1);
var import_jsx_runtime3 = __toESM(require_jsx_runtime(), 1);
function ConfirmCard({ card, store }) {
  const [dismissed, setDismissed] = (0, import_react2.useState)(false);
  if (dismissed) {
    return /* @__PURE__ */ (0, import_jsx_runtime3.jsxs)("section", { className: "wb-card wb-card-collapsed", "data-card": "confirm", children: [
      /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("p", { className: "wb-muted", children: "改动确认卡已折叠。" }),
      /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("button", { type: "button", className: "wb-btn wb-btn-small", onClick: () => setDismissed(false), children: "展开" })
    ] });
  }
  return /* @__PURE__ */ (0, import_jsx_runtime3.jsxs)("section", { className: "wb-card wb-card-confirm", "data-card": "confirm", children: [
    /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("header", { className: "wb-card-head", children: /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("h3", { children: "请确认改动" }) }),
    /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("p", { className: "wb-card-title", children: card.summary }),
    /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("ul", { className: "wb-changes", children: card.changes.map((change) => /* @__PURE__ */ (0, import_jsx_runtime3.jsxs)("li", { children: [
      /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("span", { className: "wb-change-label", children: change.label }),
      /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("span", { className: "wb-change-before", children: change.before }),
      /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("span", { "aria-hidden": "true", children: "→" }),
      /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("span", { className: "wb-change-after", children: change.after })
    ] }, change.label)) }),
    /* @__PURE__ */ (0, import_jsx_runtime3.jsxs)("div", { className: "wb-card-actions", children: [
      card.target ? /* @__PURE__ */ (0, import_jsx_runtime3.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small wb-btn-primary",
          "data-action": "open-diff",
          onClick: () => store.openCanvas(card.target),
          children: "查看差异"
        }
      ) : null,
      /* @__PURE__ */ (0, import_jsx_runtime3.jsx)("button", { type: "button", className: "wb-btn wb-btn-small", "data-action": "dismiss-confirm", onClick: () => setDismissed(true), children: "已了解" })
    ] })
  ] });
}

// src/cards/Summary.tsx
var import_jsx_runtime4 = __toESM(require_jsx_runtime(), 1);
function SummaryCard({ card, store }) {
  return /* @__PURE__ */ (0, import_jsx_runtime4.jsxs)("section", { className: "wb-card wb-card-summary", "data-card": "summary", children: [
    /* @__PURE__ */ (0, import_jsx_runtime4.jsx)("header", { className: "wb-card-head", children: /* @__PURE__ */ (0, import_jsx_runtime4.jsx)("h3", { children: card.title }) }),
    /* @__PURE__ */ (0, import_jsx_runtime4.jsx)("dl", { className: "wb-metrics", children: card.metrics.map((metric) => /* @__PURE__ */ (0, import_jsx_runtime4.jsxs)("div", { className: "wb-metric", children: [
      /* @__PURE__ */ (0, import_jsx_runtime4.jsx)("dt", { children: metric.label }),
      /* @__PURE__ */ (0, import_jsx_runtime4.jsx)("dd", { children: metric.value })
    ] }, metric.label)) }),
    card.target ? /* @__PURE__ */ (0, import_jsx_runtime4.jsx)("div", { className: "wb-card-actions", children: /* @__PURE__ */ (0, import_jsx_runtime4.jsx)(
      "button",
      {
        type: "button",
        className: "wb-btn wb-btn-small wb-btn-primary",
        "data-action": "open-canvas",
        onClick: () => store.openCanvas(card.target),
        children: "打开画布"
      }
    ) }) : null
  ] });
}

// src/cards/ConfigReceipt.tsx
var import_jsx_runtime5 = __toESM(require_jsx_runtime(), 1);
function ConfigReceiptCard({
  card,
  store
}) {
  return /* @__PURE__ */ (0, import_jsx_runtime5.jsxs)("section", { className: "wb-card wb-card-receipt", "data-card": "config_receipt", children: [
    /* @__PURE__ */ (0, import_jsx_runtime5.jsxs)("header", { className: "wb-card-head", children: [
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("h3", { children: "配置回执" }),
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("span", { className: "wb-pill", children: card.channel })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime5.jsxs)("dl", { className: "wb-kv", children: [
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("dt", { children: "修改前" }),
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("dd", { children: card.before }),
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("dt", { children: "修改后" }),
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("dd", { children: card.after }),
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("dt", { children: "费用" }),
      /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("dd", { children: card.cost ?? "本次未产生模型调用" })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("p", { className: "wb-card-note", "data-receipt-counts": "config", children: `已保存 ${card.saved} 条；补算 ${card.backfilled} 条；仍缺 ${card.missing} 条` }),
    card.failures.length > 0 ? /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("ul", { className: "wb-failures", children: card.failures.map((failure) => /* @__PURE__ */ (0, import_jsx_runtime5.jsxs)("li", { children: [
      failure.modelId,
      "：",
      failure.reason
    ] }, failure.modelId)) }) : null,
    card.missing > 0 ? /* @__PURE__ */ (0, import_jsx_runtime5.jsx)("div", { className: "wb-card-actions", children: /* @__PURE__ */ (0, import_jsx_runtime5.jsx)(
      "button",
      {
        type: "button",
        className: "wb-btn wb-btn-small",
        "data-action": "go-pricing",
        onClick: () => store.openSettings("models"),
        children: "去补价目"
      }
    ) }) : null
  ] });
}

// src/cards/Brief.tsx
var import_jsx_runtime6 = __toESM(require_jsx_runtime(), 1);
function BriefCard({
  card,
  store,
  message
}) {
  const unread = message.status !== "completed" || store.getState().unreadBriefs > 0;
  return /* @__PURE__ */ (0, import_jsx_runtime6.jsxs)("section", { className: "wb-card wb-card-brief", "data-card": "brief", "data-brief-id": card.briefId, children: [
    /* @__PURE__ */ (0, import_jsx_runtime6.jsxs)("header", { className: "wb-card-head", children: [
      /* @__PURE__ */ (0, import_jsx_runtime6.jsx)("h3", { children: card.title }),
      unread ? /* @__PURE__ */ (0, import_jsx_runtime6.jsx)("span", { className: "wb-pill wb-pill-unread", children: "未读" }) : null
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime6.jsxs)("p", { className: "wb-muted wb-small", children: [
      formatWindow(card.windowStart, card.windowEnd),
      " · 样本 ",
      card.sampleSize,
      " 条"
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime6.jsx)("p", { className: "wb-card-note", children: card.summary }),
    /* @__PURE__ */ (0, import_jsx_runtime6.jsxs)("div", { className: "wb-card-actions", children: [
      /* @__PURE__ */ (0, import_jsx_runtime6.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "brief-evidence",
          onClick: () => {
            store.openCanvas(card.target);
            store.markBriefRead();
          },
          children: "查看证据"
        }
      ),
      /* @__PURE__ */ (0, import_jsx_runtime6.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small wb-btn-primary",
          "data-action": "brief-adopt",
          onClick: () => {
            store.markBriefRead();
            void store.submitTurn(`采纳简报 ${card.briefId} 的建议，先给我一份可审阅的改动提案。`);
          },
          children: "采纳建议"
        }
      )
    ] })
  ] });
}

// src/Conversation.tsx
var import_jsx_runtime7 = __toESM(require_jsx_runtime(), 1);
function CardView({
  card,
  message,
  store,
  state
}) {
  switch (card.kind) {
    case "progress":
      return /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(ProgressCard, { card, store, state });
    case "approval":
      return /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(ApprovalCard, { card, store, state });
    case "confirm":
      return /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(ConfirmCard, { card, store });
    case "summary":
      return /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(SummaryCard, { card, store });
    case "config_receipt":
      return /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(ConfigReceiptCard, { card, store });
    case "brief":
      return /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(BriefCard, { card, store, message });
    default:
      return /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("div", {});
  }
}
function Conversation({ store, state }) {
  const { messages } = state.timeline;
  const scrollerRef = (0, import_react3.useRef)(null);
  const lastCount = (0, import_react3.useRef)(0);
  (0, import_react3.useEffect)(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;
    const nearBottom = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 160 || messages.length >= lastCount.current;
    lastCount.current = messages.length;
    if (nearBottom && messages.length > 0) {
      scroller.scrollTop = scroller.scrollHeight;
    }
  }, [messages]);
  return /* @__PURE__ */ (0, import_jsx_runtime7.jsxs)("div", { className: "wb-messages", ref: scrollerRef, "data-testid": "messages", children: [
    state.project.status === "loading" && messages.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("p", { className: "wb-muted wb-loading", role: "status", children: "正在打开会话…" }) : null,
    state.canvas.deferred ? /* @__PURE__ */ (0, import_jsx_runtime7.jsxs)("div", { className: "wb-deferred", role: "status", children: [
      /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("span", { children: "有新结果在等待查看，当前画布未保存或被固定。" }),
      /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "take-deferred-inline",
          onClick: () => store.takeDeferredCanvas(),
          children: "查看"
        }
      )
    ] }) : null,
    messages.length === 0 && state.project.status !== "loading" ? /* @__PURE__ */ (0, import_jsx_runtime7.jsxs)("div", { className: "wb-empty", children: [
      /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("h2", { children: "从一句话开始" }),
      /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("p", { className: "wb-muted", children: "例如：“按原定节奏写第 18 章，晚八点发到番茄。”" }),
      /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("p", { className: "wb-muted", children: "也可以说“给这本书定价并看本章成本”。长结果会进入右侧画布。" })
    ] }) : null,
    messages.map((message) => /* @__PURE__ */ (0, import_jsx_runtime7.jsxs)(
      "article",
      {
        className: "wb-message",
        "data-message-id": message.messageId,
        "data-role": message.role,
        "data-op-id": message.opId ?? "",
        "data-status": message.status,
        "aria-label": message.role === "user" ? "作者消息" : "码章鲸消息",
        children: [
          /* @__PURE__ */ (0, import_jsx_runtime7.jsxs)("header", { className: "wb-message-head", children: [
            /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("span", { className: "wb-message-author", children: message.role === "user" ? "作者" : "码章鲸" }),
            message.status === "pending" ? /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("span", { className: "wb-muted", children: "发送中…" }) : null,
            message.status === "streaming" ? /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("span", { className: "wb-muted", children: "正在写…" }) : null,
            message.status === "failed" ? /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("span", { className: "wb-error-text", children: "发送失败" }) : null
          ] }),
          message.text ? /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("p", { className: "wb-message-text", children: message.text }) : null,
          message.cards.length > 0 ? /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("div", { className: "wb-cards", children: message.cards.map((card) => /* @__PURE__ */ (0, import_jsx_runtime7.jsx)(
            CardView,
            {
              card,
              message,
              store,
              state
            },
            `${message.messageId}:${card.opId}:${card.kind}`
          )) }) : null
        ]
      },
      message.messageId
    )),
    state.timeline.loadState === "loading" ? /* @__PURE__ */ (0, import_jsx_runtime7.jsx)("p", { className: "wb-muted", role: "status", children: "正在同步历史…" }) : null
  ] });
}

// src/Composer.tsx
var import_react4 = __toESM(require_react(), 1);

// src/drafts.ts
function attachmentFromFile(file, index) {
  return {
    ref: `file:${index}:${file.name}`,
    name: file.name,
    size: file.size
  };
}

// src/Composer.tsx
var import_jsx_runtime8 = __toESM(require_jsx_runtime(), 1);
function Composer({
  store,
  state
}) {
  const bookId = state.project.currentBookId;
  const draft = bookId ? state.drafts[bookId] : void 0;
  const text = draft?.text ?? "";
  const fileRef = (0, import_react4.useRef)(null);
  const textRef = (0, import_react4.useRef)(null);
  const disabled = !bookId || state.project.sessionId === null;
  return /* @__PURE__ */ (0, import_jsx_runtime8.jsxs)(
    "form",
    {
      className: "wb-composer",
      "data-testid": "composer",
      "data-draft-book": bookId ?? "",
      onSubmit: (event) => {
        event.preventDefault();
        void store.submitTurn();
      },
      children: [
        draft && draft.selectedText ? /* @__PURE__ */ (0, import_jsx_runtime8.jsxs)("div", { className: "wb-selection-chip", "data-testid": "selection-chip", children: [
          /* @__PURE__ */ (0, import_jsx_runtime8.jsxs)("span", { children: [
            "引用选区：",
            draft.selectedText.slice(0, 60)
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime8.jsx)(
            "button",
            {
              type: "button",
              className: "wb-btn wb-btn-icon",
              "aria-label": "移除引用选区",
              onClick: () => store.setSelectedText(""),
              children: "×"
            }
          )
        ] }) : null,
        draft && draft.attachments.length > 0 ? /* @__PURE__ */ (0, import_jsx_runtime8.jsx)("ul", { className: "wb-attachments", "aria-label": "附件", children: draft.attachments.map((attachment) => /* @__PURE__ */ (0, import_jsx_runtime8.jsxs)("li", { children: [
          /* @__PURE__ */ (0, import_jsx_runtime8.jsx)("span", { children: attachment.name }),
          /* @__PURE__ */ (0, import_jsx_runtime8.jsx)(
            "button",
            {
              type: "button",
              className: "wb-btn wb-btn-icon",
              "aria-label": `移除附件 ${attachment.name}`,
              onClick: () => store.setAttachments(draft.attachments.filter((item) => item.ref !== attachment.ref)),
              children: "×"
            }
          )
        ] }, attachment.ref)) }) : null,
        /* @__PURE__ */ (0, import_jsx_runtime8.jsxs)("div", { className: "wb-composer-row", children: [
          /* @__PURE__ */ (0, import_jsx_runtime8.jsx)(
            "textarea",
            {
              id: "wb-composer-input",
              ref: textRef,
              className: "wb-composer-input",
              "aria-label": "消息输入",
              placeholder: "写下去，或输入一句指令…",
              rows: 2,
              value: text,
              disabled,
              onChange: (event) => store.setDraft(event.target.value),
              onKeyDown: (event) => {
                if (event.key !== "Enter" || event.shiftKey) return;
                if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
                event.preventDefault();
                void store.submitTurn();
              }
            }
          ),
          /* @__PURE__ */ (0, import_jsx_runtime8.jsxs)("div", { className: "wb-composer-side", children: [
            /* @__PURE__ */ (0, import_jsx_runtime8.jsx)(
              "input",
              {
                ref: fileRef,
                type: "file",
                multiple: true,
                className: "wb-visually-hidden",
                "aria-label": "添加附件",
                tabIndex: -1,
                onChange: (event) => {
                  const files = Array.from(event.target.files ?? []);
                  if (files.length === 0 || !bookId) return;
                  const base = state.drafts[bookId]?.attachments ?? [];
                  store.setAttachments([
                    ...base,
                    ...files.map((file, index) => attachmentFromFile(file, base.length + index))
                  ]);
                  event.target.value = "";
                }
              }
            ),
            /* @__PURE__ */ (0, import_jsx_runtime8.jsx)(
              "button",
              {
                type: "button",
                className: "wb-btn wb-btn-small",
                "data-action": "attach",
                disabled,
                onClick: () => fileRef.current?.click(),
                children: "附件"
              }
            ),
            /* @__PURE__ */ (0, import_jsx_runtime8.jsx)(
              "button",
              {
                type: "submit",
                className: "wb-btn wb-btn-primary",
                "data-action": "send",
                disabled: disabled || text.trim() === "",
                children: "发送"
              }
            )
          ] })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime8.jsx)("p", { className: "wb-composer-hint", children: "Enter 发送，Shift+Enter 换行；附件只保存引用，不上传正文。" })
      ]
    }
  );
}

// src/types.ts
function canvasKey(target) {
  return `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ""}`;
}
var EMPTY_CAPABILITIES = {
  contractMajor: 1,
  buildId: "unavailable",
  generation: "unavailable",
  hostVersion: "unavailable",
  available: {
    models: false,
    search: false,
    authorChannel: false,
    protectedInput: false,
    filePicker: false,
    notifications: false
  },
  degraded: [],
  pricing: { providers: [] }
};

// src/reducer.ts
var EMPTY_DRAFT = (bookId) => ({
  bookId,
  text: "",
  attachments: [],
  selectedText: "",
  updatedAt: 0
});
function emptyCanvas() {
  return {
    open: false,
    target: null,
    dirty: false,
    pinned: false,
    deferred: null,
    deferredCount: 0,
    mobileSubview: false
  };
}
function initialState(workspaceId = "") {
  return {
    project: {
      workspaceId,
      books: [],
      currentBookId: null,
      sessionId: null,
      sessionRev: 0,
      generation: 0,
      capabilities: null,
      status: "idle",
      error: null
    },
    timeline: { messages: [], lastSeq: 0, loadState: "idle", error: null },
    activeRun: { run: null, steps: {}, usage: null },
    approvals: {},
    canvas: emptyCanvas(),
    canvasResources: {},
    canvasDrafts: {},
    drafts: {},
    layout: { width: 0, mode: "wide", split: 44, slot: "chat" },
    overlays: [],
    settings: {
      tab: "models",
      savingPrice: false,
      priceReceipt: null,
      priceError: null,
      grants: [],
      grantsLoading: false,
      grantsError: null,
      revokingGrantId: null,
      costs: null,
      costsLoading: false,
      costsError: null,
      costQuery: { groupBy: "chapter" }
    },
    notices: [],
    noticeSeq: 0,
    unreadBriefs: 0,
    approvingApprovalId: null,
    controllingRun: false
  };
}
function isMetaCurrent(state, meta) {
  if (state.project.sessionId !== meta.sessionId) return false;
  if (state.project.generation !== meta.generation) return false;
  if (meta.bookId !== null && state.project.currentBookId !== meta.bookId) return false;
  return true;
}
function withNotice(state, text, tone = "info") {
  const id = `n-${state.noticeSeq + 1}`;
  return {
    ...state,
    noticeSeq: state.noticeSeq + 1,
    notices: [...state.notices.slice(-2), { id, text, tone }]
  };
}
function cardKey(messageId, card) {
  return `${messageId}::${card.opId}`;
}
function mergeCards(existing, incoming) {
  const map = /* @__PURE__ */ new Map();
  for (const card of existing) map.set(`${card.opId}::${card.kind}`, card);
  for (const card of incoming) map.set(`${card.opId}::${card.kind}`, card);
  return [...map.values()];
}
function mergeMessage(messages, incoming, seq) {
  const next = incoming.seq > 0 ? incoming : { ...incoming, seq };
  const byClient = next.clientMessageId !== null ? messages.findIndex((message) => message.clientMessageId === next.clientMessageId) : -1;
  const byId = messages.findIndex((message) => message.messageId === next.messageId);
  const index = byClient >= 0 ? byClient : byId;
  if (index < 0) return [...messages, next];
  const copy = messages.slice();
  const previous = copy[index];
  if (!previous) return [...messages, next];
  const merged = {
    ...previous,
    ...next,
    seq: next.seq > 0 ? next.seq : previous.seq,
    cards: mergeCards(previous.cards, next.cards)
  };
  copy[index] = merged;
  return copy.filter((message, position) => position === index || message.messageId !== merged.messageId);
}
function approvalCard(approval) {
  return {
    kind: "approval",
    cardId: `card-${approval.approvalId}`,
    opId: approval.opId,
    approvalId: approval.approvalId,
    operation: approval.operation,
    preview: approval.preview,
    scope: approval.scope,
    destination: approval.destination,
    budget: approval.budget,
    risk: approval.risk,
    policyRev: approval.policyRev,
    expiresAt: approval.expiresAt,
    status: approval.status,
    decision: approval.decision
  };
}
function upsertCard(messages, messageId, card, seq) {
  const index = messages.findIndex((message2) => message2.messageId === messageId);
  if (index < 0) {
    const placeholder = {
      messageId,
      clientMessageId: null,
      role: "assistant",
      text: "",
      seq,
      createdAt: (/* @__PURE__ */ new Date()).toISOString(),
      status: "completed",
      opId: card.opId,
      cards: [card]
    };
    return [...messages, placeholder];
  }
  const copy = messages.slice();
  const message = copy[index];
  if (!message) return messages;
  const cards = message.cards.slice();
  const key = cardKey(messageId, card);
  const existing = cards.findIndex((item) => cardKey(messageId, item) === key);
  if (existing >= 0) cards[existing] = card;
  else cards.push(card);
  copy[index] = { ...message, cards };
  return copy;
}
function updateProgress(messages, run) {
  return messages.map((message) => {
    if (!message.cards.some((card) => card.kind === "progress" && card.runId === run.runId)) return message;
    return {
      ...message,
      cards: message.cards.map(
        (card) => card.kind === "progress" && card.runId === run.runId ? { ...card, status: run.status, stage: run.phase } : card
      )
    };
  });
}
function sameBook(state, target) {
  return state.project.currentBookId !== null && target.bookId === state.project.currentBookId;
}
function applyCanvasOpen(state, target, mode, resource) {
  if (!sameBook(state, target)) {
    return withNotice(state, "该结果属于另一本书，已保留在对应会话，不会在当前书打开。", "warn");
  }
  const resources = resource ? { ...state.canvasResources, [canvasKey(target)]: resource } : state.canvasResources;
  const blocking = state.canvas.open && (state.canvas.dirty || state.canvas.pinned);
  if (mode === "auto" && blocking) {
    return {
      ...state,
      canvasResources: resources,
      canvas: {
        ...state.canvas,
        deferred: target,
        deferredCount: state.canvas.deferredCount + 1
      }
    };
  }
  const nextLayout = state.layout.mode === "medium" ? { ...state.layout, slot: "canvas" } : state.layout;
  return {
    ...state,
    canvasResources: resources,
    layout: nextLayout,
    canvas: {
      ...state.canvas,
      open: true,
      target,
      dirty: false,
      deferred: null,
      deferredCount: 0,
      mobileSubview: state.layout.mode === "narrow" ? true : state.canvas.mobileSubview
    }
  };
}
function approveCard(card, approvalId, decision) {
  if (card.kind !== "approval" || card.approvalId !== approvalId) return null;
  return { ...card, status: "resolved", decision: decision.decision };
}
function reducer(state, action) {
  switch (action.type) {
    case "BOOT_START":
      return { ...state, project: { ...state.project, status: "loading", error: null } };
    case "BOOT_FAILED":
      return withNotice(
        { ...state, project: { ...state.project, status: "error", error: action.error } },
        action.error,
        "error"
      );
    case "BOOKS_LOADED": {
      const current = state.project.currentBookId && action.books.some((book) => book.bookId === state.project.currentBookId) ? state.project.currentBookId : action.books[0]?.bookId ?? null;
      return {
        ...state,
        project: {
          ...state.project,
          books: action.books,
          capabilities: action.capabilities,
          currentBookId: current,
          status: action.books.length === 0 ? "ready" : "loading"
        }
      };
    }
    case "BOOK_ACTIVATED": {
      return {
        ...state,
        project: {
          ...state.project,
          currentBookId: action.bookId,
          sessionId: action.session?.sessionId ?? null,
          sessionRev: action.session?.sessionRev ?? 0,
          generation: action.generation,
          status: action.session ? "loading" : "loading",
          error: null
        },
        timeline: { messages: [], lastSeq: 0, loadState: "idle", error: null },
        activeRun: { run: null, steps: {}, usage: null },
        approvals: {},
        canvas: emptyCanvas(),
        canvasResources: {},
        canvasDrafts: {},
        overlays: [],
        layout: { ...state.layout, slot: "chat" },
        unreadBriefs: 0,
        settings: {
          ...state.settings,
          grants: [],
          grantsLoading: false,
          grantsError: null,
          revokingGrantId: null,
          costs: null,
          costsLoading: false,
          costsError: null,
          priceReceipt: null,
          priceError: null
        }
      };
    }
    case "SESSION_ACTIVATED":
      return {
        ...state,
        project: {
          ...state.project,
          sessionId: action.session.sessionId,
          sessionRev: action.session.sessionRev
        }
      };
    case "SNAPSHOT": {
      if (!isMetaCurrent(state, action.meta)) return state;
      const snapshot = action.snapshot;
      if (snapshot.sessionId && snapshot.sessionId !== state.project.sessionId) return state;
      const approvals = {};
      for (const approval of snapshot.approvals ?? []) approvals[approval.approvalId] = approval;
      let messages = snapshot.messages ?? [];
      for (const approval of snapshot.approvals ?? []) {
        messages = upsertCard(messages, approval.messageId, approvalCard(approval), snapshot.asOfSeq ?? 0);
      }
      return {
        ...state,
        project: {
          ...state.project,
          sessionRev: snapshot.sessionRev ?? state.project.sessionRev,
          status: "ready",
          error: null
        },
        timeline: {
          messages,
          lastSeq: snapshot.asOfSeq ?? state.timeline.lastSeq,
          loadState: "ready",
          error: null
        },
        activeRun: { run: snapshot.run ?? null, steps: {}, usage: null },
        approvals,
        canvasResources: { ...state.canvasResources, ...snapshot.resources ?? {} }
      };
    }
    case "TIMELINE_LOADING":
      return { ...state, timeline: { ...state.timeline, loadState: "loading" } };
    case "TIMELINE_ERROR":
      if (!isMetaCurrent(state, action.meta)) return state;
      return withNotice(
        { ...state, timeline: { ...state.timeline, loadState: "error", error: action.error } },
        action.error,
        "error"
      );
    case "OPTIMISTIC":
      if (!isMetaCurrent(state, action.meta)) return state;
      return {
        ...state,
        timeline: {
          ...state.timeline,
          messages: [...state.timeline.messages, action.message]
        }
      };
    case "TURN_ACK": {
      if (!isMetaCurrent(state, action.meta)) return state;
      let found = false;
      const messages = state.timeline.messages.map((message) => {
        if (message.clientMessageId !== action.clientMessageId) return message;
        found = true;
        return { ...message, messageId: action.messageId, status: "accepted" };
      }).filter(
        (message, index, list) => list.findIndex((candidate) => candidate.messageId === message.messageId) === index
      );
      const committed = found ? messages : state.timeline.messages;
      const withReply = committed;
      return {
        ...state,
        project: { ...state.project, sessionRev: action.sessionRev },
        timeline: {
          ...state.timeline,
          messages: withReply,
          lastSeq: state.timeline.lastSeq
        },
        activeRun: {
          ...state.activeRun,
          run: state.activeRun.run ?? {
            runId: action.runId,
            status: "running",
            rev: 0,
            phase: "排队",
            planRev: 0,
            model: null,
            startedAt: (/* @__PURE__ */ new Date()).toISOString(),
            updatedAt: (/* @__PURE__ */ new Date()).toISOString(),
            stepCount: 0
          }
        }
      };
    }
    case "TURN_FAILED": {
      if (!isMetaCurrent(state, action.meta)) return state;
      const next = {
        ...state,
        timeline: {
          ...state.timeline,
          messages: state.timeline.messages.filter(
            (message) => message.clientMessageId !== action.clientMessageId
          )
        }
      };
      const draft = next.drafts[action.meta.bookId ?? ""];
      if (draft && draft.text === "") {
        next.drafts = {
          ...next.drafts,
          [draft.bookId]: { ...draft, text: action.matchText, updatedAt: Date.now() }
        };
      }
      return withNotice(next, action.error, "error");
    }
    case "EVENT": {
      if (!isMetaCurrent(state, action.meta)) return state;
      const event = action.event;
      if (event.kind === "delta") {
        if (event.sessionId !== state.project.sessionId) return state;
        if (event.bookId !== null && event.bookId !== state.project.currentBookId) return state;
        const index = state.timeline.messages.findIndex((message2) => message2.messageId === event.messageId);
        if (index < 0) {
          const message2 = {
            messageId: event.messageId,
            clientMessageId: null,
            role: "assistant",
            text: event.text,
            seq: 0,
            createdAt: (/* @__PURE__ */ new Date()).toISOString(),
            status: "streaming",
            opId: null,
            cards: []
          };
          return {
            ...state,
            timeline: { ...state.timeline, messages: [...state.timeline.messages, message2] }
          };
        }
        const messages = state.timeline.messages.slice();
        const message = messages[index];
        if (!message) return state;
        messages[index] = { ...message, text: message.text + event.text, status: "streaming" };
        return { ...state, timeline: { ...state.timeline, messages } };
      }
      if (event.seq <= state.timeline.lastSeq) return state;
      const base = {
        ...state,
        timeline: { ...state.timeline, lastSeq: event.seq }
      };
      const seq = event.seq;
      switch (event.type) {
        case "message.accepted":
        case "message.completed": {
          const message = event.payload.message;
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: mergeMessage(base.timeline.messages, message, seq)
            }
          };
        }
        case "message.delta": {
          const { runId, text } = event.payload;
          if (!text) return base;
          const messageId = `assistant:${runId}`;
          const existing = base.timeline.messages.find((message) => message.messageId === messageId);
          if (existing) {
            return {
              ...base,
              timeline: {
                ...base.timeline,
                messages: base.timeline.messages.map(
                  (message) => message.messageId === messageId ? { ...message, text: message.text + text } : message
                )
              }
            };
          }
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: [
                ...base.timeline.messages,
                {
                  messageId,
                  clientMessageId: null,
                  role: "assistant",
                  text,
                  seq,
                  createdAt: event.occurredAt,
                  status: "streaming",
                  opId: null,
                  cards: []
                }
              ]
            }
          };
        }
        case "run.state":
          return {
            ...base,
            activeRun: { ...base.activeRun, run: event.payload.run },
            timeline: {
              ...base.timeline,
              messages: updateProgress(base.timeline.messages, event.payload.run)
            }
          };
        case "tool.intent":
        case "tool.result": {
          const step = event.payload.step;
          return {
            ...base,
            activeRun: { ...base.activeRun, steps: { ...base.activeRun.steps, [step.stepId]: step } },
            timeline: {
              ...base.timeline,
              messages: updateProgressCards(base.timeline.messages, event.runId, step.summary)
            }
          };
        }
        case "approval.requested": {
          const approval = event.payload.approval;
          const approvals = { ...base.approvals, [approval.approvalId]: approval };
          const card = {
            kind: "approval",
            cardId: `card-${approval.approvalId}`,
            opId: approval.opId,
            approvalId: approval.approvalId,
            operation: approval.operation,
            scope: approval.scope,
            destination: approval.destination,
            budget: approval.budget,
            risk: approval.risk,
            policyRev: approval.policyRev,
            expiresAt: approval.expiresAt,
            status: approval.status,
            decision: approval.decision
          };
          return {
            ...base,
            approvals,
            timeline: {
              ...base.timeline,
              messages: upsertCard(base.timeline.messages, approval.messageId, card, seq)
            }
          };
        }
        case "approval.resolved": {
          const { approvalId, receipt } = event.payload;
          const existing = base.approvals[approvalId];
          if (!existing) return base;
          const approvals = {
            ...base.approvals,
            [approvalId]: { ...existing, status: "resolved", decision: receipt.decision }
          };
          const messages = base.timeline.messages.map((message) => ({
            ...message,
            cards: message.cards.map(
              (card) => approveCard(card, approvalId, receipt) ?? card
            )
          }));
          return { ...base, approvals, timeline: { ...base.timeline, messages } };
        }
        case "canvas.open": {
          const { target, mode, resource } = event.payload;
          const opened = applyCanvasOpen(base, target, mode === "auto" ? "auto" : "manual", resource);
          return opened;
        }
        case "config.receipt":
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: upsertCard(base.timeline.messages, event.payload.messageId, event.payload.card, seq)
            }
          };
        case "usage.settled": {
          const payload = event.payload;
          return {
            ...base,
            activeRun: {
              ...base.activeRun,
              usage: {
                attemptId: `run:${payload.runId}`,
                uncachedInput: null,
                cacheRead: null,
                cacheWrite: null,
                outputTotal: null,
                reasoning: null,
                reasoningIncludedInOutput: null,
                protocol: "aggregate",
                source: "reported"
              },
              run: base.activeRun.run ? { ...base.activeRun.run, status: base.activeRun.run.status } : base.activeRun.run
            }
          };
        }
        case "brief.ready": {
          const message = event.payload.message;
          return {
            ...base,
            timeline: {
              ...base.timeline,
              messages: mergeMessage(base.timeline.messages, message, seq)
            },
            unreadBriefs: base.unreadBriefs + 1
          };
        }
        case "publication.state":
        case "job.state":
          return withNotice(base, event.type === "publication.state" ? event.payload.detail : "任务状态已更新", "info");
        default:
          return base;
      }
    }
    case "APPROVAL_SUBMITTING":
      return { ...state, approvingApprovalId: action.approvalId };
    case "APPROVAL_DECIDED": {
      if (!isMetaCurrent(state, action.meta)) return state;
      const existing = state.approvals[action.receipt.approvalId];
      if (!existing) return state;
      const approvals = {
        ...state.approvals,
        [action.receipt.approvalId]: {
          ...existing,
          status: "resolved",
          decision: action.receipt.decision,
          policyRev: action.receipt.policyRev
        }
      };
      const messages = state.timeline.messages.map((message) => ({
        ...message,
        cards: message.cards.map((card) => approveCard(card, action.receipt.approvalId, action.receipt) ?? card)
      }));
      return withNotice(
        {
          ...state,
          approvals,
          approvingApprovalId: null,
          timeline: { ...state.timeline, messages }
        },
        action.receipt.decision === "deny" ? "已拒绝本次操作" : "已记录审批决定",
        "success"
      );
    }
    case "RUN_CONTROL_SUBMITTING":
      return { ...state, controllingRun: action.value };
    case "RUN_CONTROL_DONE": {
      if (!isMetaCurrent(state, action.meta)) return state;
      return withNotice(
        {
          ...state,
          controllingRun: false,
          activeRun: state.activeRun.run ? {
            ...state.activeRun,
            run: { ...state.activeRun.run, rev: action.receipt.rev, status: action.receipt.status }
          } : state.activeRun
        },
        action.receipt.status === "cancelled" ? "已取消运行" : "运行状态已更新",
        "success"
      );
    }
    case "CANVAS_OPEN": {
      if (!isMetaCurrent(state, action.meta)) return state;
      return applyCanvasOpen(state, action.target, action.mode, action.resource);
    }
    case "CANVAS_DEFERRED_TAKE": {
      if (!isMetaCurrent(state, action.meta)) return state;
      const target = state.canvas.deferred;
      if (!target) return state;
      return applyCanvasOpen(state, target, "manual", state.canvasResources[canvasKey(target)] ?? null);
    }
    case "CANVAS_CLOSE":
      return {
        ...state,
        canvas: { ...emptyCanvas(), pinned: state.canvas.pinned },
        layout: { ...state.layout, slot: "chat" }
      };
    case "CANVAS_PIN":
      return { ...state, canvas: { ...state.canvas, pinned: action.pinned } };
    case "CANVAS_EDIT": {
      const target = state.canvas.target;
      if (!target) return state;
      const key = canvasKey(target);
      const previous = state.canvasDrafts[key];
      return {
        ...state,
        canvas: { ...state.canvas, dirty: true },
        canvasDrafts: {
          ...state.canvasDrafts,
          [key]: {
            bookId: target.bookId,
            resourceId: target.resourceId,
            text: action.text,
            dirty: true,
            epoch: (previous?.epoch ?? 0) + 1
          }
        }
      };
    }
    case "CANVAS_SAVED": {
      const target = state.canvas.target;
      if (!target) return state;
      const key = canvasKey(target);
      const draft = state.canvasDrafts[key];
      return withNotice(
        {
          ...state,
          canvas: { ...state.canvas, dirty: false },
          canvasDrafts: draft ? { ...state.canvasDrafts, [key]: { ...draft, dirty: false } } : state.canvasDrafts,
          canvasResources: state.canvasResources[key] ? {
            ...state.canvasResources,
            [key]: { ...state.canvasResources[key], versionId: action.versionId }
          } : state.canvasResources
        },
        "已生成新版本并记录正文摘要",
        "success"
      );
    }
    case "DRAFT_CHANGED": {
      const previous = state.drafts[action.bookId] ?? EMPTY_DRAFT(action.bookId);
      return {
        ...state,
        drafts: {
          ...state.drafts,
          [action.bookId]: {
            ...previous,
            text: action.text ?? previous.text,
            attachments: action.attachments ?? previous.attachments,
            selectedText: action.selectedText ?? previous.selectedText,
            updatedAt: Date.now()
          }
        }
      };
    }
    case "DRAFT_CLEAR": {
      const previous = state.drafts[action.bookId];
      if (!previous) return state;
      return {
        ...state,
        drafts: {
          ...state.drafts,
          [action.bookId]: { ...previous, text: "", attachments: [], selectedText: "", updatedAt: Date.now() }
        }
      };
    }
    case "DRAFT_RESTORE": {
      const previous = state.drafts[action.bookId] ?? EMPTY_DRAFT(action.bookId);
      return {
        ...state,
        drafts: {
          ...state.drafts,
          [action.bookId]: { ...previous, text: action.text, updatedAt: Date.now() }
        }
      };
    }
    case "LAYOUT":
      return {
        ...state,
        layout: {
          ...state.layout,
          width: action.width,
          mode: action.mode,
          slot: action.mode === "narrow" ? "chat" : state.layout.slot
        }
      };
    case "SPLIT":
      return { ...state, layout: { ...state.layout, split: Math.max(30, Math.min(70, action.split)) } };
    case "SLOT":
      return {
        ...state,
        layout: { ...state.layout, slot: action.slot },
        canvas: state.layout.mode === "narrow" ? { ...state.canvas, mobileSubview: action.slot === "canvas" } : state.canvas
      };
    case "MOBILE_CANVAS":
      return { ...state, canvas: { ...state.canvas, mobileSubview: action.open } };
    case "OVERLAY_OPEN":
      return { ...state, overlays: [...state.overlays, action.overlay] };
    case "OVERLAY_CLOSE_TOP":
      return { ...state, overlays: state.overlays.slice(0, -1) };
    case "OVERLAY_CLOSE_ALL":
      return { ...state, overlays: [] };
    case "SETTINGS_TAB":
      return {
        ...state,
        settings: { ...state.settings, tab: action.tab },
        overlays: state.overlays.map(
          (overlay) => overlay.kind === "settings" ? { ...overlay, tab: action.tab } : overlay
        )
      };
    case "PRICE_SAVING":
      return { ...state, settings: { ...state.settings, savingPrice: action.value, priceError: null } };
    case "PRICE_RECEIPT":
      return {
        ...state,
        settings: {
          ...state.settings,
          savingPrice: false,
          priceReceipt: action.receipt,
          priceError: action.error
        }
      };
    case "GRANTS_LOADING":
      return { ...state, settings: { ...state.settings, grantsLoading: true, grantsError: null } };
    case "GRANTS_LOADED":
      return { ...state, settings: { ...state.settings, grants: action.grants, grantsLoading: false } };
    case "GRANTS_ERROR":
      return {
        ...state,
        settings: { ...state.settings, grantsLoading: false, grantsError: action.error }
      };
    case "GRANT_REVOKING":
      return { ...state, settings: { ...state.settings, revokingGrantId: action.grantId } };
    case "GRANT_REVOKED":
      return withNotice(
        {
          ...state,
          settings: {
            ...state.settings,
            revokingGrantId: null,
            grants: state.settings.grants.map(
              (grant) => grant.grantId === action.grant.grantId ? action.grant : grant
            )
          }
        },
        "已撤销授权，尚未提交的调用将被阻止",
        "success"
      );
    case "COSTS_LOADING":
      return { ...state, settings: { ...state.settings, costsLoading: true, costsError: null } };
    case "COSTS_LOADED":
      return { ...state, settings: { ...state.settings, costs: action.report, costsLoading: false } };
    case "COSTS_ERROR":
      return { ...state, settings: { ...state.settings, costsLoading: false, costsError: action.error } };
    case "COST_QUERY":
      return { ...state, settings: { ...state.settings, costQuery: action.query } };
    case "CAPABILITIES":
      return { ...state, project: { ...state.project, capabilities: action.capabilities } };
    case "NOTICE":
      return withNotice(state, action.text, action.tone);
    case "NOTICE_CLEAR":
      return { ...state, notices: state.notices.filter((notice) => notice.id !== action.id) };
    case "BRIEF_READ":
      return { ...state, unreadBriefs: Math.max(0, state.unreadBriefs - 1) };
    default: {
      const _never = action;
      return _never;
    }
  }
}
function updateProgressCards(messages, runId, summary) {
  if (runId === null) return messages;
  return messages.map((message) => {
    if (!message.cards.some((card) => card.kind === "progress" && card.runId === runId)) return message;
    return {
      ...message,
      cards: message.cards.map(
        (card) => card.kind === "progress" && card.runId === runId ? { ...card, recentResult: summary } : card
      )
    };
  });
}
function canvasResourceFor(state, target) {
  if (!target) return null;
  return state.canvasResources[canvasKey(target)] ?? null;
}
function errorText(error) {
  if (typeof error === "string") return error;
  const code = "code" in error ? error.code : "internal_error";
  const message = "message" in error ? error.message : "请求失败";
  const map = {
    approval_required: "需要作者批准后才能继续。",
    stale_approval: "审批或策略版本已变化，请刷新后重试。",
    forbidden: "当前通道无权执行该操作。",
    resync_required: "会话事件游标已过期，正在按快照重建。",
    contract_mismatch: "服务端返回的数据结构不符合 v1 契约，请更新宿主或服务端。",
    capability_unavailable: "宿主能力暂不可用，请检查模型或搜索连接。",
    needs_login: "账号登录已失效，请重新登录。",
    budget_exceeded: "预算已用尽，请调整预算或范围。",
    idempotency_conflict: "同一消息编号提交了不同内容，请重新发送。",
    revision_conflict: "版本已变化，请刷新后再操作。",
    needs_reconciliation: "外部效果待核验，请勿重复提交。"
  };
  if (code === "forbidden" && message.includes("作者会话令牌")) return message;
  return map[code] ?? message;
}

// src/canvas/Chapter.tsx
var import_react5 = __toESM(require_react(), 1);
var import_jsx_runtime9 = __toESM(require_jsx_runtime(), 1);
function ChapterCanvas({
  resource,
  target,
  store,
  state
}) {
  const draft = state.canvasDrafts[canvasKey(target)];
  const value = draft?.text ?? resource.content;
  const textareaRef = (0, import_react5.useRef)(null);
  return /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("div", { className: "wb-chapter", "data-chapter-id": resource.resourceId, children: [
    /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("div", { className: "wb-chapter-meta", children: [
      /* @__PURE__ */ (0, import_jsx_runtime9.jsx)("span", { children: resource.title }),
      /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("span", { className: "wb-muted wb-small", children: [
        "版本 ",
        resource.versionId
      ] })
    ] }),
    resource.diff ? /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("section", { className: "wb-diff", "aria-label": "正文差异", children: [
      /* @__PURE__ */ (0, import_jsx_runtime9.jsx)("h3", { children: resource.diff.summary }),
      /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("div", { className: "wb-diff-columns", children: [
        /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("div", { children: [
          /* @__PURE__ */ (0, import_jsx_runtime9.jsx)("h4", { children: "原文" }),
          /* @__PURE__ */ (0, import_jsx_runtime9.jsx)("pre", { children: resource.diff.base })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("div", { children: [
          /* @__PURE__ */ (0, import_jsx_runtime9.jsx)("h4", { children: "候选稿" }),
          /* @__PURE__ */ (0, import_jsx_runtime9.jsx)("pre", { children: resource.diff.candidate })
        ] })
      ] })
    ] }) : null,
    /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("label", { className: "wb-chapter-editor", children: [
      /* @__PURE__ */ (0, import_jsx_runtime9.jsx)("span", { children: "正文（局部草稿）" }),
      /* @__PURE__ */ (0, import_jsx_runtime9.jsx)(
        "textarea",
        {
          ref: textareaRef,
          "aria-label": "章节正文",
          value,
          rows: 16,
          onChange: (event) => store.editCanvas(event.target.value)
        }
      )
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime9.jsxs)("div", { className: "wb-card-actions", children: [
      /* @__PURE__ */ (0, import_jsx_runtime9.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "quote-selection",
          onClick: () => {
            const textarea = textareaRef.current;
            if (!textarea) return;
            const start = textarea.selectionStart ?? 0;
            const end = textarea.selectionEnd ?? start;
            const selected = value.slice(start, end).trim();
            if (!selected) {
              store.notify("先在正文里选中一段文字。", "warn");
              return;
            }
            store.setSelectedText(selected);
            document.getElementById("wb-composer-input")?.focus();
            store.notify("已引用选区，发送时会随本次命令带上。", "success");
          },
          children: "引用选区"
        }
      ),
      /* @__PURE__ */ (0, import_jsx_runtime9.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small wb-btn-primary",
          "data-action": "save-chapter",
          onClick: () => void store.saveCanvas(),
          children: "保存草稿"
        }
      )
    ] })
  ] });
}

// src/canvas/OutlineWorld.tsx
var import_jsx_runtime10 = __toESM(require_jsx_runtime(), 1);
function OutlineWorldCanvas({ resource }) {
  return /* @__PURE__ */ (0, import_jsx_runtime10.jsxs)("div", { className: "wb-outline", children: [
    /* @__PURE__ */ (0, import_jsx_runtime10.jsxs)("section", { "aria-label": "大纲", children: [
      /* @__PURE__ */ (0, import_jsx_runtime10.jsxs)("h3", { children: [
        resource.title,
        " · 大纲"
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("ol", { className: "wb-outline-tree", children: resource.outline.map((node) => /* @__PURE__ */ (0, import_jsx_runtime10.jsxs)("li", { "data-depth": node.depth, style: { paddingLeft: `${(node.depth - 1) * 16}px` }, children: [
        /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("span", { className: "wb-outline-title", children: node.title }),
        /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("span", { className: "wb-muted wb-small", children: node.summary })
      ] }, node.nodeId)) })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime10.jsxs)("section", { "aria-label": "人物", children: [
      /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("h3", { children: "人物" }),
      /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("ul", { className: "wb-characters", children: resource.characters.map((character) => /* @__PURE__ */ (0, import_jsx_runtime10.jsxs)("li", { className: "wb-character", children: [
        /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("span", { className: "wb-character-name", children: character.name }),
        /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("span", { className: "wb-pill", children: character.role }),
        /* @__PURE__ */ (0, import_jsx_runtime10.jsx)("p", { className: "wb-muted wb-small", children: character.note })
      ] }, character.characterId)) })
    ] })
  ] });
}

// src/canvas/Cost.tsx
var import_react6 = __toESM(require_react(), 1);
var import_jsx_runtime11 = __toESM(require_jsx_runtime(), 1);
function CostCanvas({
  store,
  state
}) {
  const { costs, costsLoading, costsError, costQuery } = state.settings;
  const [groupBy, setGroupBy] = (0, import_react6.useState)(costQuery.groupBy);
  const [chapterId, setChapterId] = (0, import_react6.useState)(costQuery.chapterId ?? "");
  const [from, setFrom] = (0, import_react6.useState)(costQuery.from ?? "");
  const [to, setTo] = (0, import_react6.useState)(costQuery.to ?? "");
  (0, import_react6.useEffect)(() => {
    void store.loadCosts();
  }, []);
  const refresh = () => {
    void store.loadCosts({
      groupBy,
      ...chapterId ? { chapterId } : {},
      ...from ? { from } : {},
      ...to ? { to } : {}
    });
  };
  return /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("div", { className: "wb-cost", children: [
    /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)(
      "form",
      {
        className: "wb-cost-filters",
        "aria-label": "成本筛选",
        onSubmit: (event) => {
          event.preventDefault();
          refresh();
        },
        children: [
          /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("label", { children: [
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("span", { children: "分组" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)(
              "select",
              {
                value: groupBy,
                "aria-label": "成本分组",
                onChange: (event) => setGroupBy(event.target.value),
                children: [
                  /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("option", { value: "chapter", children: "按章节" }),
                  /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("option", { value: "book", children: "按作品" }),
                  /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("option", { value: "day", children: "按日期" }),
                  /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("option", { value: "model", children: "按模型" }),
                  /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("option", { value: "scene", children: "按场景" })
                ]
              }
            )
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("label", { children: [
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("span", { children: "章节" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("input", { value: chapterId, onChange: (event) => setChapterId(event.target.value), placeholder: "可选", "aria-label": "章节筛选" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("label", { children: [
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("span", { children: "开始" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("input", { type: "date", value: from, onChange: (event) => setFrom(event.target.value), "aria-label": "开始日期" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("label", { children: [
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("span", { children: "结束" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("input", { type: "date", value: to, onChange: (event) => setTo(event.target.value), "aria-label": "结束日期" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("button", { type: "submit", className: "wb-btn wb-btn-small wb-btn-primary", "data-action": "refresh-costs", children: "刷新" })
        ]
      }
    ),
    costsLoading ? /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("p", { className: "wb-muted", role: "status", children: "正在读取账本…" }) : null,
    costsError ? /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("p", { className: "wb-error-text", children: costsError }) : null,
    costs ? /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)(import_jsx_runtime11.Fragment, { children: [
      /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("section", { className: "wb-cost-totals", "aria-label": "合计", children: [
        /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("h3", { children: "分币种合计" }),
        costs.totals.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("p", { className: "wb-muted", children: "所选范围没有计费记录。" }) : null,
        /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("div", { className: "wb-cost-currency-grid", children: costs.totals.map((total) => /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("article", { className: "wb-currency", "data-currency": total.currency, children: [
          /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("h4", { children: total.currency }),
          /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("dl", { className: "wb-kv", children: [
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dt", { children: "已实扣" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dd", { children: total.billed }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dt", { children: "按价目计算" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dd", { children: total.rated }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dt", { children: "估算" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dd", { children: total.estimated }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dt", { children: "未知笔数" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("dd", { "data-unknown-count": total.unknownCount, children: total.unknownCount })
          ] })
        ] }, `${total.key}-${total.currency}`)) })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("section", { "aria-label": "分组明细", children: [
        /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("h3", { children: [
          "按",
          costs.groupBy === "chapter" ? "章节" : costs.groupBy === "book" ? "作品" : costs.groupBy === "day" ? "日期" : costs.groupBy === "model" ? "模型" : "场景",
          "分组"
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("table", { className: "wb-table", children: [
          /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("thead", { children: /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("tr", { children: [
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("th", { scope: "col", children: "分组" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("th", { scope: "col", children: "币种" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("th", { scope: "col", children: "已实扣" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("th", { scope: "col", children: "按价目" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("th", { scope: "col", children: "估算" }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("th", { scope: "col", children: "未知" })
          ] }) }),
          /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("tbody", { children: costs.groups.map((group) => /* @__PURE__ */ (0, import_jsx_runtime11.jsxs)("tr", { children: [
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("th", { scope: "row", children: group.label }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("td", { children: group.currency }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("td", { children: group.billed }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("td", { children: group.rated }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("td", { children: group.estimated }),
            /* @__PURE__ */ (0, import_jsx_runtime11.jsx)("td", { children: group.unknownCount })
          ] }, `${group.key}-${group.currency}`)) })
        ] })
      ] })
    ] }) : null
  ] });
}

// src/canvas/Insights.tsx
var import_jsx_runtime12 = __toESM(require_jsx_runtime(), 1);
function InsightsCanvas({
  resource,
  store
}) {
  return /* @__PURE__ */ (0, import_jsx_runtime12.jsxs)("div", { className: "wb-insights", children: [
    /* @__PURE__ */ (0, import_jsx_runtime12.jsxs)("header", { className: "wb-insights-head", children: [
      /* @__PURE__ */ (0, import_jsx_runtime12.jsx)("h3", { children: resource.title }),
      /* @__PURE__ */ (0, import_jsx_runtime12.jsxs)("p", { className: "wb-muted wb-small", children: [
        formatWindow(resource.windowStart, resource.windowEnd),
        " · 样本 ",
        resource.sampleSize,
        " 条"
      ] })
    ] }),
    resource.briefs.map((brief) => /* @__PURE__ */ (0, import_jsx_runtime12.jsxs)("article", { className: "wb-brief", "data-brief-id": brief.briefId, children: [
      /* @__PURE__ */ (0, import_jsx_runtime12.jsx)("h4", { children: brief.title }),
      /* @__PURE__ */ (0, import_jsx_runtime12.jsx)("p", { className: "wb-card-note", children: brief.summary }),
      /* @__PURE__ */ (0, import_jsx_runtime12.jsx)("ul", { className: "wb-evidence", children: brief.evidence.map((item) => /* @__PURE__ */ (0, import_jsx_runtime12.jsxs)("li", { "data-evidence-id": item.evidenceId, children: [
        /* @__PURE__ */ (0, import_jsx_runtime12.jsx)("span", { className: "wb-pill", children: item.label }),
        /* @__PURE__ */ (0, import_jsx_runtime12.jsx)("blockquote", { children: item.excerpt }),
        /* @__PURE__ */ (0, import_jsx_runtime12.jsx)("cite", { children: item.sourceRef })
      ] }, item.evidenceId)) }),
      /* @__PURE__ */ (0, import_jsx_runtime12.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "adopt-brief",
          onClick: () => void store.submitTurn(`采纳简报 ${brief.briefId}，先给我一份可审阅的改纲提案。`),
          children: "采纳为改纲提案"
        }
      )
    ] }, brief.briefId))
  ] });
}

// src/canvas/RunReceipt.tsx
var import_jsx_runtime13 = __toESM(require_jsx_runtime(), 1);
function RunReceiptCanvas({ resource }) {
  return /* @__PURE__ */ (0, import_jsx_runtime13.jsxs)("div", { className: "wb-receipt", children: [
    /* @__PURE__ */ (0, import_jsx_runtime13.jsxs)("p", { children: [
      /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("span", { className: "wb-pill", "data-status": resource.status, children: RUN_STATUS_LABEL[resource.status] }),
      /* @__PURE__ */ (0, import_jsx_runtime13.jsxs)("span", { className: "wb-muted wb-small", children: [
        "运行 ",
        resource.runId
      ] })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime13.jsxs)("section", { "aria-label": "步骤", children: [
      /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("h3", { children: "步骤" }),
      /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("ol", { className: "wb-steps", children: resource.steps.map((step) => /* @__PURE__ */ (0, import_jsx_runtime13.jsxs)("li", { "data-step-status": step.status, children: [
        /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("span", { className: "wb-step-tool", children: step.toolId }),
        /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("span", { className: "wb-muted", children: step.summary }),
        /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("span", { className: "wb-small", children: step.status === "completed" ? "完成" : step.status === "failed" ? "失败" : "进行中" })
      ] }, step.stepId)) })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime13.jsxs)("section", { "aria-label": "外部效果", children: [
      /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("h3", { children: "外部效果" }),
      resource.effects.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("p", { className: "wb-muted", children: "本次没有外部写入。" }) : null,
      /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("ul", { className: "wb-effects", children: resource.effects.map((effect) => /* @__PURE__ */ (0, import_jsx_runtime13.jsxs)("li", { "data-effect-state": effect.state, children: [
        /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("span", { children: effect.label }),
        /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("span", { className: "wb-pill", children: effect.state }),
        effect.receiptRef ? /* @__PURE__ */ (0, import_jsx_runtime13.jsx)("code", { children: effect.receiptRef }) : null
      ] }, effect.effectId)) })
    ] })
  ] });
}

// src/CanvasHost.tsx
var import_jsx_runtime14 = __toESM(require_jsx_runtime(), 1);
var KIND_LABEL = {
  chapter: "章节与差异",
  outline_world: "大纲与世界资料",
  cost: "成本",
  insights: "番茄洞察",
  run_receipt: "任务与发布回执"
};
function CanvasHost({
  store,
  state
}) {
  const target = state.canvas.target;
  const resource = canvasResourceFor(state, target);
  const narrow = state.layout.mode === "narrow";
  const title = target ? KIND_LABEL[target.kind] : "画布";
  const draft = target ? state.canvasDrafts[canvasKey(target)] : void 0;
  return /* @__PURE__ */ (0, import_jsx_runtime14.jsxs)("div", { className: "wb-canvas-inner", "data-canvas-kind": target?.kind ?? "empty", children: [
    /* @__PURE__ */ (0, import_jsx_runtime14.jsxs)("header", { className: "wb-canvas-head", children: [
      narrow ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-small",
          "data-action": "canvas-back",
          "aria-label": "返回对话",
          onClick: () => store.mobileBack(),
          children: "← 返回"
        }
      ) : null,
      /* @__PURE__ */ (0, import_jsx_runtime14.jsxs)("div", { className: "wb-canvas-title", children: [
        /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("h2", { children: title }),
        target ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("span", { className: "wb-muted wb-small", children: target.resourceId }) : null,
        draft?.dirty || state.canvas.dirty ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("span", { className: "wb-pill wb-pill-dirty", children: "未保存" }) : null
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime14.jsxs)("div", { className: "wb-canvas-actions", children: [
        state.canvas.deferred ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(
          "button",
          {
            type: "button",
            className: "wb-btn wb-btn-small",
            "data-action": "take-deferred-canvas",
            onClick: () => store.takeDeferredCanvas(),
            children: "查看新结果"
          }
        ) : null,
        target ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(
          "button",
          {
            type: "button",
            className: "wb-btn wb-btn-small",
            "data-action": "pin-canvas",
            "aria-pressed": state.canvas.pinned,
            title: "固定后新结果不会自动替换当前画布",
            onClick: () => store.togglePin(),
            children: state.canvas.pinned ? "已固定" : "固定"
          }
        ) : null,
        target ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(
          "button",
          {
            type: "button",
            className: "wb-btn wb-btn-small",
            "data-action": "close-canvas",
            "aria-label": "关闭画布",
            onClick: () => store.closeCanvas(),
            children: "关闭"
          }
        ) : null
      ] })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("div", { className: "wb-canvas-body", "data-testid": "canvas-body", children: !target ? /* @__PURE__ */ (0, import_jsx_runtime14.jsxs)("div", { className: "wb-empty wb-canvas-empty", children: [
      /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("h2", { children: "画布是空的" }),
      /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("p", { className: "wb-muted", children: "长文、设定、成本与回执会在这里打开。" }),
      state.project.currentBookId ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-primary",
          "data-action": "open-cost",
          onClick: () => store.openCanvas({
            kind: "cost",
            bookId: state.project.currentBookId,
            resourceId: "cost",
            versionId: null,
            sourceMessageId: null
          }),
          children: "查看本章成本"
        }
      ) : null
    ] }) : target.kind === "cost" ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(CostCanvas, { store, state }) : resource === null ? /* @__PURE__ */ (0, import_jsx_runtime14.jsxs)("div", { className: "wb-empty", children: [
      /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("h2", { children: "资源尚未加载" }),
      /* @__PURE__ */ (0, import_jsx_runtime14.jsx)("p", { className: "wb-muted", children: "回到消息里重新打开，或等实时事件补齐内容。" })
    ] }) : resource.kind === "chapter" ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(ChapterCanvas, { resource, target, store, state }) : resource.kind === "outline_world" ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(OutlineWorldCanvas, { resource }) : resource.kind === "insights" ? /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(InsightsCanvas, { resource, store }) : /* @__PURE__ */ (0, import_jsx_runtime14.jsx)(RunReceiptCanvas, { resource }) })
  ] });
}

// src/OverlayHost.tsx
var import_react8 = __toESM(require_react(), 1);

// src/settings/ModelsPricing.tsx
var import_react7 = __toESM(require_react(), 1);
var import_jsx_runtime15 = __toESM(require_jsx_runtime(), 1);
var DECIMAL = /^(0|[1-9][0-9]*)(\.[0-9]{1,12})?$/;
function today() {
  return (/* @__PURE__ */ new Date()).toISOString().slice(0, 10);
}
function PriceRow({
  providerId,
  providerLabel,
  modelId,
  modelLabel,
  store,
  saving,
  expectedRev
}) {
  const [currency, setCurrency] = (0, import_react7.useState)("CNY");
  const [input, setInput] = (0, import_react7.useState)("");
  const [output, setOutput] = (0, import_react7.useState)("");
  const [cacheRead, setCacheRead] = (0, import_react7.useState)("");
  const [cacheWrite, setCacheWrite] = (0, import_react7.useState)("");
  const [reasoning, setReasoning] = (0, import_react7.useState)("");
  const [effective, setEffective] = (0, import_react7.useState)(today());
  const [localError, setLocalError] = (0, import_react7.useState)(null);
  const save = () => {
    if (!DECIMAL.test(input) || !DECIMAL.test(output)) {
      setLocalError("输入与输出单价必须是十进制字符串，例如 2 或 8.5。");
      return;
    }
    for (const value of [cacheRead, cacheWrite, reasoning]) {
      if (value !== "" && !DECIMAL.test(value)) {
        setLocalError("缓存与推理单价留空表示未知，填写时必须是十进制字符串。");
        return;
      }
    }
    setLocalError(null);
    void store.savePrice(providerId, {
      modelId,
      expectedRev,
      effectiveFromUtc: `${effective}T00:00:00Z`,
      currency,
      input,
      output,
      cacheRead: cacheRead === "" ? null : cacheRead,
      cacheWrite: cacheWrite === "" ? null : cacheWrite,
      reasoning: reasoning === "" ? null : reasoning,
      inheritInputFor: []
    });
  };
  return /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)(
    "form",
    {
      className: "wb-price-row",
      "data-price-model": modelId,
      "data-provider-id": providerId,
      "aria-label": `为 ${modelLabel} 新增价目`,
      onSubmit: (event) => {
        event.preventDefault();
        save();
      },
      children: [
        /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("div", { className: "wb-price-head", children: [
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("div", { className: "wb-price-ident", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("strong", { children: providerLabel }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { className: "wb-muted wb-small", children: modelLabel })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("code", { className: "wb-price-model-code", children: modelId })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("div", { className: "wb-price-grid", children: [
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("label", { className: "wb-price-field", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: "币种" }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("select", { value: currency, onChange: (event) => setCurrency(event.target.value), "data-field": "currency", children: [
              /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("option", { value: "CNY", children: "CNY" }),
              /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("option", { value: "USD", children: "USD" })
            ] })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("label", { className: "wb-price-field", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: "输入 / 百万" }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("input", { inputMode: "decimal", placeholder: "例如 2.0", value: input, onChange: (event) => setInput(event.target.value), "data-field": "input" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("label", { className: "wb-price-field", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: "输出 / 百万" }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("input", { inputMode: "decimal", placeholder: "例如 8.0", value: output, onChange: (event) => setOutput(event.target.value), "data-field": "output" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("label", { className: "wb-price-field", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: "缓存读" }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("input", { inputMode: "decimal", placeholder: "留空表示未知", value: cacheRead, onChange: (event) => setCacheRead(event.target.value), "data-field": "cacheRead" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("label", { className: "wb-price-field", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: "缓存写" }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("input", { inputMode: "decimal", placeholder: "留空表示未知", value: cacheWrite, onChange: (event) => setCacheWrite(event.target.value), "data-field": "cacheWrite" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("label", { className: "wb-price-field", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: "推理" }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("input", { inputMode: "decimal", placeholder: "留空表示未知", value: reasoning, onChange: (event) => setReasoning(event.target.value), "data-field": "reasoning" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("label", { className: "wb-price-field wb-price-field-date", children: [
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: "生效日期" }),
            /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("input", { type: "date", value: effective, onChange: (event) => setEffective(event.target.value), "data-field": "effectiveFrom" })
          ] })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("div", { className: "wb-price-foot", children: [
          localError ? /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("p", { className: "wb-error-text wb-small", children: localError }) : /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { className: "wb-muted wb-small", children: "单位：元 / 美元每百万 Token" }),
          /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("button", { type: "submit", className: "wb-btn wb-btn-small wb-btn-primary", "data-action": "save-price", disabled: saving, children: "保存价目" })
        ] })
      ]
    }
  );
}
function ModelsPricing({
  store,
  state
}) {
  const providers = state.project.capabilities?.pricing?.providers ?? [];
  const priceRevFor = (providerId, model) => {
    const receipt = state.settings.priceReceipt;
    if (receipt && receipt.providerId === providerId && receipt.modelId === model.modelId) {
      return receipt.rev;
    }
    if (typeof model.priceRev === "number") return model.priceRev;
    return model.hasPriceHistory ? 1 : 0;
  };
  const missing = providers.flatMap(
    (provider) => provider.models.filter((model) => !model.hasPriceHistory).map((model) => ({ provider, model }))
  );
  const priced = providers.flatMap(
    (provider) => provider.models.filter((model) => model.hasPriceHistory).map((model) => ({ provider, model }))
  );
  const { priceReceipt, priceError, savingPrice } = state.settings;
  return /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("div", { className: "wb-pricing", children: [
    /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("section", { "aria-label": "无历史价目的模型", children: [
      /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("h3", { children: "无历史价目的模型" }),
      /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("p", { className: "wb-muted wb-small", children: "新模型即使没有任何调用记录也可以直接新增报价；保存结果回到会话与设置回执。" }),
      missing.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("p", { className: "wb-muted", "data-testid": "no-missing-prices", children: "当前绑定模型都已有价目。" }) : /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("div", { className: "wb-price-list", children: missing.map(({ provider, model }) => /* @__PURE__ */ (0, import_jsx_runtime15.jsx)(
        PriceRow,
        {
          providerId: provider.providerId,
          providerLabel: provider.label,
          modelId: model.modelId,
          modelLabel: model.label,
          store,
          saving: savingPrice,
          expectedRev: priceRevFor(provider.providerId, model)
        },
        `${provider.providerId}:${model.modelId}`
      )) })
    ] }),
    priced.length > 0 ? /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("section", { "aria-label": "已有价目", children: [
      /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("h3", { children: "已有历史价目" }),
      /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("ul", { className: "wb-priced-list", children: priced.map(({ provider, model }) => /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("li", { children: [
        /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { children: provider.label }),
        /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("code", { children: model.modelId }),
        /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("span", { className: "wb-pill", children: "已计价" })
      ] }, `${provider.providerId}:${model.modelId}`)) })
    ] }) : null,
    priceReceipt ? /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("div", { className: "wb-receipt-box", role: "status", "data-price-receipt": true, children: [
      /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("p", { children: `已保存 ${priceReceipt.saved} 条；补算 ${priceReceipt.backfilled} 条；仍缺 ${priceReceipt.missing} 条` }),
      /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("p", { className: "wb-muted wb-small", children: [
        priceReceipt.providerId,
        " / ",
        priceReceipt.modelId,
        " · 版本 ",
        priceReceipt.rev
      ] }),
      priceReceipt.failures.length > 0 ? /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("ul", { className: "wb-failures", children: priceReceipt.failures.map((failure) => /* @__PURE__ */ (0, import_jsx_runtime15.jsxs)("li", { children: [
        failure.modelId,
        "：",
        failure.reason
      ] }, failure.modelId)) }) : null
    ] }) : null,
    priceError ? /* @__PURE__ */ (0, import_jsx_runtime15.jsx)("p", { className: "wb-error-text", children: priceError }) : null
  ] });
}

// src/settings/Permissions.tsx
var import_jsx_runtime16 = __toESM(require_jsx_runtime(), 1);
function Permissions({
  store,
  state
}) {
  const { grantsLoading, grantsError } = state.settings;
  const bookId = state.project.currentBookId;
  const grants = state.settings.grants.filter(
    (grant) => !bookId || !grant.scope.bookId || grant.scope.bookId === bookId
  );
  return /* @__PURE__ */ (0, import_jsx_runtime16.jsxs)("div", { className: "wb-permissions", children: [
    /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("h3", { children: "已记住的授权" }),
    /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("p", { className: "wb-muted wb-small", children: "撤销会立即阻止尚未提交的调用；在途写入转为核验。模型不能自行扩大或授予范围。" }),
    grantsLoading ? /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("p", { className: "wb-muted", role: "status", children: "正在读取授权…" }) : null,
    grantsError ? /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("p", { className: "wb-error-text", children: grantsError }) : null,
    !grantsLoading && grants.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("p", { className: "wb-muted", children: "当前作品没有持久授权。首次操作会发授权卡。" }) : null,
    /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("ul", { className: "wb-grants", children: grants.map((grant) => /* @__PURE__ */ (0, import_jsx_runtime16.jsxs)(
      "li",
      {
        className: "wb-grant",
        "data-grant-id": grant.grantId,
        "data-grant-tool": grant.toolPattern,
        "data-revoked": grant.revokedAt ? "true" : "false",
        children: [
          /* @__PURE__ */ (0, import_jsx_runtime16.jsxs)("div", { className: "wb-grant-head", children: [
            /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("code", { children: grant.toolPattern }),
            /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("span", { className: "wb-pill", children: RISK_LABEL[grant.riskCeiling] }),
            /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("span", { className: "wb-pill", children: grant.effect === "allow" ? "允许" : "拒绝" }),
            grant.revokedAt ? /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("span", { className: "wb-pill wb-pill-revoked", children: "已撤销" }) : null
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime16.jsx)("p", { className: "wb-small", children: scopeText(grant.scope) }),
          /* @__PURE__ */ (0, import_jsx_runtime16.jsxs)("p", { className: "wb-muted wb-small", children: [
            "主体 ",
            grant.subject,
            grant.expiresAt ? ` · 至 ${grant.expiresAt}` : " · 长期有效",
            grant.usesRemaining !== null ? ` · 剩余 ${grant.usesRemaining} 次` : ""
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime16.jsx)(
            "button",
            {
              type: "button",
              className: "wb-btn wb-btn-small wb-btn-danger",
              "data-action": "revoke-grant",
              disabled: Boolean(grant.revokedAt) || state.settings.revokingGrantId === grant.grantId,
              onClick: () => store.requestRevoke(grant),
              children: grant.revokedAt ? "已撤销" : "撤销"
            }
          )
        ]
      },
      grant.grantId
    )) })
  ] });
}

// src/OverlayHost.tsx
var import_jsx_runtime17 = __toESM(require_jsx_runtime(), 1);
function OverlayHost({
  store,
  state,
  overlay
}) {
  const dialogRef = (0, import_react8.useRef)(null);
  const focusStack = (0, import_react8.useRef)([]);
  const lastFocused = (0, import_react8.useRef)(null);
  const depthRef = (0, import_react8.useRef)(0);
  const depth = state.overlays.length;
  (0, import_react8.useEffect)(() => {
    if (depth > depthRef.current) {
      const active = document.activeElement;
      const candidate = active instanceof HTMLElement && active !== document.body ? active : lastFocused.current;
      if (candidate) focusStack.current.push(candidate);
      if (dialogRef.current) {
        focusFirst(dialogRef.current);
        announce(
          overlay?.kind === "settings" ? "设置已打开" : overlay?.kind === "revoke-confirm" ? "撤销确认已打开" : "确认对话框已打开"
        );
      }
    } else if (depth < depthRef.current) {
      const previous = focusStack.current.pop();
      window.setTimeout(() => {
        const action = previous?.getAttribute("data-action") ?? null;
        let target = previous && previous.isConnected ? previous : null;
        if (!target && action && dialogRef.current) {
          target = dialogRef.current.querySelector(`[data-action="${action}"]`);
        }
        if (!target && dialogRef.current) {
          target = focusableWithin(dialogRef.current)[0] ?? null;
        }
        target?.focus();
      }, 0);
    }
    depthRef.current = depth;
  }, [depth, overlay]);
  (0, import_react8.useEffect)(() => {
    if (!overlay) return void 0;
    const focusHandler = (event) => {
      if (event.target instanceof HTMLElement && dialogRef.current?.contains(event.target)) {
        lastFocused.current = event.target;
      }
    };
    document.addEventListener("focusin", focusHandler);
    const handler = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        store.closeOverlay();
        return;
      }
      if (event.key === "Tab" && dialogRef.current) {
        createFocusTrap(dialogRef.current).onKeyDown(event);
      }
    };
    document.addEventListener("keydown", handler, true);
    return () => {
      document.removeEventListener("keydown", handler, true);
      document.removeEventListener("focusin", focusHandler);
    };
  }, [overlay, store]);
  return /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("div", { className: "wb-overlay-host", "data-overlay-host": true, children: overlay ? /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
    "div",
    {
      className: "wb-overlay-backdrop",
      onMouseDown: (event) => {
        if (event.target === event.currentTarget) store.closeOverlay();
      },
      children: /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
        "div",
        {
          className: "wb-overlay",
          role: "dialog",
          "aria-modal": "true",
          "aria-labelledby": "wb-overlay-title",
          ref: dialogRef,
          "data-overlay-kind": overlay.kind,
          children: overlay.kind === "settings" ? /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(SettingsDialog, { store, state, tab: overlay.tab }) : overlay.kind === "revoke-confirm" ? /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-dialog wb-dialog-small", children: [
            /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("h2", { id: "wb-overlay-title", children: "撤销授权" }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("p", { children: [
              "确定撤销 ",
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("code", { children: overlay.grantLabel }),
              "？撤销后未提交的调用会被阻止，在途写入转为核验。"
            ] }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-card-actions", children: [
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("button", { type: "button", className: "wb-btn", "data-action": "cancel-revoke", onClick: () => store.closeOverlay(), children: "取消" }),
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
                "button",
                {
                  type: "button",
                  className: "wb-btn wb-btn-danger",
                  "data-action": "confirm-revoke",
                  "data-autofocus": true,
                  onClick: () => void store.confirmRevoke(overlay.grantId),
                  children: "确认撤销"
                }
              )
            ] })
          ] }) : overlay.kind === "canvas-open-confirm" ? /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-dialog wb-dialog-small", children: [
            /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("h2", { id: "wb-overlay-title", children: "当前画布有未保存修改" }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("p", { children: "打开新结果会离开当前编辑位置。可以先继续编辑，或放弃修改并打开新结果。" }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-card-actions", children: [
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("button", { type: "button", className: "wb-btn", "data-autofocus": true, onClick: () => store.closeOverlay(), children: "继续编辑" }),
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
                "button",
                {
                  type: "button",
                  className: "wb-btn wb-btn-danger",
                  "data-action": "discard-and-open",
                  onClick: () => store.confirmCanvasOpen(overlay.target),
                  children: "放弃并打开"
                }
              )
            ] })
          ] }) : overlay.kind === "book-switch-confirm" ? /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-dialog wb-dialog-small", children: [
            /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("h2", { id: "wb-overlay-title", children: "切换作品会丢弃未保存的画布修改" }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("p", { children: "当前章节草稿还没有保存。留在本作品继续编辑，或放弃修改并切换到另一本书。" }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-card-actions", children: [
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("button", { type: "button", className: "wb-btn", "data-action": "cancel-book-switch", "data-autofocus": true, onClick: () => store.closeOverlay(), children: "继续编辑" }),
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
                "button",
                {
                  type: "button",
                  className: "wb-btn wb-btn-danger",
                  "data-action": "confirm-book-switch",
                  onClick: () => void store.confirmBookSwitch(overlay.bookId),
                  children: "放弃并切换"
                }
              )
            ] })
          ] }) : /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-dialog wb-dialog-small", children: [
            /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("h2", { id: "wb-overlay-title", children: "关闭画布？" }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("p", { children: "当前章节草稿还没有保存。关闭后草稿仍保留在本机，重新打开可继续。" }),
            /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-card-actions", children: [
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("button", { type: "button", className: "wb-btn", "data-autofocus": true, onClick: () => store.closeOverlay(), children: "继续编辑" }),
              /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("button", { type: "button", className: "wb-btn wb-btn-danger", "data-action": "discard-canvas", onClick: () => store.forceCloseCanvas(), children: "关闭画布" })
            ] })
          ] })
        }
      )
    }
  ) : null });
}
function SettingsDialog({
  store,
  state,
  tab
}) {
  return /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-dialog wb-settings-dialog", children: [
    /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("header", { className: "wb-dialog-head", children: [
      /* @__PURE__ */ (0, import_jsx_runtime17.jsx)("h2", { id: "wb-overlay-title", children: "设置" }),
      /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
        "button",
        {
          type: "button",
          className: "wb-btn wb-btn-icon",
          "aria-label": "关闭设置",
          "data-action": "close-settings",
          onClick: () => store.closeOverlay(),
          children: "×"
        }
      )
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime17.jsxs)("div", { className: "wb-tabs", role: "tablist", "aria-label": "设置分类", children: [
      /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
        "button",
        {
          type: "button",
          role: "tab",
          id: "wb-tab-models",
          "aria-selected": tab === "models",
          "aria-controls": "wb-panel-models",
          "data-tab": "models",
          "data-autofocus": true,
          className: "wb-btn",
          onClick: () => store.setSettingsTab("models"),
          children: "模型与成本"
        }
      ),
      /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
        "button",
        {
          type: "button",
          role: "tab",
          id: "wb-tab-permissions",
          "aria-selected": tab === "permissions",
          "aria-controls": "wb-panel-permissions",
          "data-tab": "permissions",
          className: "wb-btn",
          onClick: () => store.setSettingsTab("permissions"),
          children: "权限策略"
        }
      )
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(
      "div",
      {
        className: "wb-settings-body",
        role: "tabpanel",
        id: tab === "models" ? "wb-panel-models" : "wb-panel-permissions",
        "aria-labelledby": tab === "models" ? "wb-tab-models" : "wb-tab-permissions",
        children: tab === "models" ? /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(ModelsPricing, { store, state }) : /* @__PURE__ */ (0, import_jsx_runtime17.jsx)(Permissions, { store, state })
      }
    )
  ] });
}

// src/App.tsx
var import_jsx_runtime18 = __toESM(require_jsx_runtime(), 1);
function useWorkbench(store) {
  return (0, import_react9.useSyncExternalStore)(store.subscribe, store.getState, store.getState);
}
function App({ store }) {
  const state = useWorkbench(store);
  const rootRef = (0, import_react9.useRef)(null);
  const shellRef = (0, import_react9.useRef)(null);
  const liveRef = (0, import_react9.useRef)(null);
  const bootStarted = (0, import_react9.useRef)(false);
  const overlay = state.overlays[state.overlays.length - 1] ?? null;
  const [creatingBook, setCreatingBook] = (0, import_react9.useState)(false);
  const [newBookTitle, setNewBookTitle] = (0, import_react9.useState)("");
  (0, import_react9.useEffect)(() => {
    if (bootStarted.current) return;
    bootStarted.current = true;
    void store.bootstrap();
  }, [store]);
  (0, import_react9.useEffect)(() => {
    bindLiveRegion(liveRef.current);
  }, []);
  (0, import_react9.useEffect)(() => {
    const latest = state.notices[state.notices.length - 1];
    if (latest) announce(latest.text);
  }, [state.notices]);
  (0, import_react9.useEffect)(() => {
    const root = rootRef.current;
    if (!root) return void 0;
    const measure = () => {
      const width = Math.round(root.getBoundingClientRect().width);
      if (width > 0) store.setLayout(width);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(root);
    return () => observer.disconnect();
  }, [store]);
  (0, import_react9.useEffect)(() => {
    const shell = shellRef.current;
    if (!shell) return;
    if (overlay) {
      shell.setAttribute("inert", "");
      shell.setAttribute("aria-hidden", "true");
    } else {
      shell.removeAttribute("inert");
      shell.removeAttribute("aria-hidden");
    }
  }, [overlay]);
  const { project, layout, canvas } = state;
  const mode = layout.mode;
  const mobileCanvas = mode === "narrow" && canvas.mobileSubview;
  const chatVisible = mode === "narrow" ? !mobileCanvas : !(mode === "medium" && layout.slot === "canvas");
  const canvasVisible = mode === "wide" ? true : mode === "medium" ? layout.slot === "canvas" : canvas.mobileSubview;
  const bodyStyle = { "--wb-split": `${layout.split}%` };
  return /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)(
    "div",
    {
      className: "wb-root",
      ref: rootRef,
      "data-layout": mode,
      "data-width": layout.width,
      "data-slot": layout.slot,
      "data-mobile-canvas": mobileCanvas ? "true" : "false",
      "data-canvas-open": canvas.open ? "true" : "false",
      children: [
        /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)("div", { className: "wb-shell", ref: shellRef, children: [
          /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)("header", { className: "wb-header", children: [
            /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)("div", { className: "wb-brand", "aria-label": "码章鲸", children: [
              /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("span", { className: "wb-brand-mark", "aria-hidden": "true", children: "鲸" }),
              /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("span", { className: "wb-brand-name", children: "码章鲸" })
            ] }),
            /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)("label", { className: "wb-book-select", children: [
              /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("span", { className: "wb-visually-hidden", children: "当前作品" }),
              /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)(
                "select",
                {
                  "aria-label": "当前作品",
                  value: project.currentBookId ?? "",
                  onChange: (event) => {
                    const next = event.target.value;
                    if (next) void store.selectBook(next);
                  },
                  disabled: project.books.length === 0,
                  children: [
                    project.books.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("option", { value: "", children: "尚无作品" }) : null,
                    project.books.map((book) => /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("option", { value: book.bookId, children: book.title }, book.bookId))
                  ]
                }
              )
            ] }),
            project.books.length === 0 ? creatingBook ? /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)(
              "form",
              {
                className: "wb-new-book",
                onSubmit: (event) => {
                  event.preventDefault();
                  const title = newBookTitle.trim();
                  if (!title) return;
                  void store.createBook(title);
                  setCreatingBook(false);
                  setNewBookTitle("");
                },
                children: [
                  /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
                    "input",
                    {
                      autoFocus: true,
                      "aria-label": "新作品名称",
                      "data-testid": "new-book-title",
                      placeholder: "作品名",
                      value: newBookTitle,
                      onChange: (event) => setNewBookTitle(event.target.value)
                    }
                  ),
                  /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("button", { type: "submit", className: "wb-btn wb-btn-small", "data-testid": "create-book-submit", children: "创建" })
                ]
              }
            ) : /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
              "button",
              {
                type: "button",
                className: "wb-btn wb-btn-small",
                "data-testid": "create-first-book",
                onClick: () => setCreatingBook(true),
                children: "新建作品"
              }
            ) : null,
            state.unreadBriefs > 0 ? /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("span", { className: "wb-badge", "data-testid": "unread-briefs", children: `${state.unreadBriefs} 条未读简报` }) : null,
            /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("div", { className: "wb-header-spacer" }),
            canvas.deferred ? /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
              "button",
              {
                type: "button",
                className: "wb-btn wb-btn-small",
                "data-action": "take-deferred",
                onClick: () => store.takeDeferredCanvas(),
                children: "查看新结果"
              }
            ) : null,
            mode === "medium" ? /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)("div", { className: "wb-segmented", role: "group", "aria-label": "对话与画布切换", children: [
              /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
                "button",
                {
                  type: "button",
                  className: "wb-btn wb-btn-small",
                  "data-action": "slot-chat",
                  "aria-pressed": layout.slot === "chat",
                  onClick: () => store.setSlot("chat"),
                  children: "对话"
                }
              ),
              /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
                "button",
                {
                  type: "button",
                  className: "wb-btn wb-btn-small",
                  "data-action": "slot-canvas",
                  "aria-pressed": layout.slot === "canvas",
                  onClick: () => store.setSlot("canvas"),
                  children: "画布"
                }
              )
            ] }) : null,
            mode === "narrow" ? /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
              "button",
              {
                type: "button",
                className: "wb-btn wb-btn-small",
                "data-action": mobileCanvas ? "canvas-back" : "open-canvas-panel",
                onClick: () => mobileCanvas ? store.mobileBack() : store.setSlot("canvas"),
                children: mobileCanvas ? "返回对话" : "画布"
              }
            ) : null,
            /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
              "button",
              {
                type: "button",
                className: "wb-btn wb-btn-small wb-settings-button",
                "data-action": "open-settings",
                "aria-haspopup": "dialog",
                onClick: () => store.openSettings("models"),
                children: "设置"
              }
            )
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)("div", { className: "wb-body", style: bodyStyle, children: [
            /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("section", { className: "wb-chat", "aria-label": "对话", hidden: !chatVisible, children: /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(Conversation, { store, state }) }),
            mode === "wide" ? /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
              "div",
              {
                className: "wb-splitter",
                role: "separator",
                "aria-orientation": "vertical",
                "aria-label": "调整对话与画布宽度",
                "aria-valuemin": 30,
                "aria-valuemax": 70,
                "aria-valuenow": Math.round(layout.split),
                tabIndex: 0,
                onKeyDown: (event) => {
                  if (event.key === "ArrowLeft") {
                    event.preventDefault();
                    store.setSplit(layout.split - 2);
                  } else if (event.key === "ArrowRight") {
                    event.preventDefault();
                    store.setSplit(layout.split + 2);
                  }
                },
                onPointerDown: (event) => {
                  event.preventDefault();
                  const body = event.currentTarget.parentElement;
                  if (!body) return;
                  const move = (moveEvent) => {
                    const rect = body.getBoundingClientRect();
                    if (rect.width <= 0) return;
                    const raw = (moveEvent.clientX - rect.left) / rect.width * 100;
                    const min = 360 / rect.width * 100;
                    const max = 100 - 420 / rect.width * 100;
                    store.setSplit(Math.max(min, Math.min(max, raw)));
                  };
                  const up = () => {
                    window.removeEventListener("pointermove", move);
                    window.removeEventListener("pointerup", up);
                  };
                  window.addEventListener("pointermove", move);
                  window.addEventListener("pointerup", up);
                }
              }
            ) : null,
            /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("section", { className: "wb-canvas", "aria-label": "画布", hidden: !canvasVisible, children: /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(CanvasHost, { store, state }) }),
            !mobileCanvas ? /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(Composer, { store, state }) : null
          ] })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(OverlayHost, { store, state, overlay }),
        /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("div", { className: "wb-live", ref: liveRef, role: "status", "aria-live": "polite", "aria-atomic": "true" }),
        state.notices.length > 0 ? /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("div", { className: "wb-notices", "aria-label": "提示", children: state.notices.map((notice) => /* @__PURE__ */ (0, import_jsx_runtime18.jsxs)("div", { className: "wb-notice", "data-tone": notice.tone, children: [
          /* @__PURE__ */ (0, import_jsx_runtime18.jsx)("span", { children: notice.text }),
          /* @__PURE__ */ (0, import_jsx_runtime18.jsx)(
            "button",
            {
              type: "button",
              className: "wb-btn wb-btn-icon",
              "aria-label": "关闭提示",
              onClick: () => store.dispatch({ type: "NOTICE_CLEAR", id: notice.id }),
              children: "×"
            }
          )
        ] }, notice.id)) }) : null
      ]
    }
  );
}

// src/transport.ts
var RETRYABLE = /* @__PURE__ */ new Set(["capability_unavailable", "rate_limited", "internal_error"]);
var WorkbenchApiError = class extends Error {
  constructor(envelope, status = 0) {
    super(envelope.message);
    this.name = "WorkbenchApiError";
    this.code = envelope.code;
    this.retryable = envelope.retryable;
    this.details = envelope.details;
    this.opId = envelope.opId;
    this.status = status;
  }
  toEnvelope() {
    return {
      code: this.code,
      message: this.message,
      retryable: this.retryable,
      details: this.details,
      opId: this.opId
    };
  }
};
function parseErrorEnvelope(payload, status, fallbackOpId = null) {
  if (payload && typeof payload === "object") {
    const raw = payload;
    const code = typeof raw.code === "string" ? raw.code : "internal_error";
    const message = typeof raw.message === "string" ? raw.message : `请求失败（HTTP ${status}）`;
    const retryable = typeof raw.retryable === "boolean" ? raw.retryable : RETRYABLE.has(code);
    const details = raw.details && typeof raw.details === "object" ? raw.details : {};
    const opId = typeof raw.opId === "string" ? raw.opId : fallbackOpId;
    return { code, message, retryable, details, opId };
  }
  return {
    code: "internal_error",
    message: `请求失败（HTTP ${status}）`,
    retryable: true,
    details: {},
    opId: fallbackOpId
  };
}
function toWorkbenchError(error, fallbackOpId = null) {
  if (error instanceof WorkbenchApiError) return error;
  if (error instanceof Error) {
    return new WorkbenchApiError(
      { code: "internal_error", message: error.message, retryable: true, details: {}, opId: fallbackOpId },
      0
    );
  }
  return new WorkbenchApiError(
    { code: "internal_error", message: "未知错误", retryable: true, details: {}, opId: fallbackOpId },
    0
  );
}
function isRecord(value) {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
function contractMismatch(message, details = {}) {
  return new WorkbenchApiError(
    { code: "contract_mismatch", message, retryable: false, details, opId: null },
    0
  );
}
function asString(value, fallback = "") {
  return typeof value === "string" ? value : fallback;
}
function asNumber(value, fallback = 0) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}
function sessionRevOf(value) {
  return asNumber(value.sessionRev, asNumber(value.revision, 0));
}
function normalizeSnapshot(payload) {
  if (!isRecord(payload)) {
    throw contractMismatch("会话快照不是对象", { received: typeof payload });
  }
  const session = isRecord(payload.session) ? payload.session : payload;
  const rawMessages = payload.messages;
  if (!Array.isArray(rawMessages)) {
    throw contractMismatch("会话快照缺少消息数组", { keys: Object.keys(payload) });
  }
  const messages = rawMessages.map((item, index) => {
    if (!isRecord(item)) {
      throw contractMismatch("快照消息不是对象", { index });
    }
    const role = item.role;
    const status = item.status;
    return {
      messageId: asString(item.messageId, `snapshot-message-${index}`),
      clientMessageId: typeof item.clientMessageId === "string" ? item.clientMessageId : null,
      role: role === "user" || role === "assistant" || role === "system" || role === "tool" ? role : "assistant",
      text: asString(item.text),
      seq: asNumber(item.seq, index + 1),
      createdAt: asString(item.createdAt, asString(item.createdUtc)),
      status: status === "pending" || status === "accepted" || status === "streaming" || status === "failed" ? status : "completed",
      opId: typeof item.opId === "string" ? item.opId : null,
      cards: Array.isArray(item.cards) ? item.cards : []
    };
  });
  const approvals = Array.isArray(payload.approvals) ? payload.approvals : [];
  const resources = isRecord(payload.resources) ? payload.resources : {};
  return {
    sessionId: asString(session.sessionId),
    scope: session.scope === "workspace" ? "workspace" : "book",
    bookId: typeof session.bookId === "string" ? session.bookId : null,
    sessionRev: sessionRevOf(session),
    asOfSeq: asNumber(payload.asOfSeq),
    messages,
    run: isRecord(payload.run) ? payload.run : null,
    approvals,
    resources
  };
}
function flattenCostGroups(rawGroups, unknownCount, totals = false) {
  const result = [];
  let unknownAssigned = false;
  for (const rawGroup of rawGroups) {
    if (!isRecord(rawGroup) || !isRecord(rawGroup.byCurrency)) continue;
    const group = asString(rawGroup.group, "unattributed");
    for (const [currency, rawBucket] of Object.entries(rawGroup.byCurrency)) {
      if (!isRecord(rawBucket)) continue;
      const billed = Number(rawBucket.billed ?? 0);
      const rated = Number(rawBucket.rated ?? 0);
      const estimated = Number(rawBucket.estimated ?? 0);
      result.push({
        key: totals ? currency : group,
        label: totals ? currency : group,
        currency,
        billed: String(Number.isFinite(billed) ? billed : 0),
        rated: String(Number.isFinite(rated) ? rated : 0),
        estimated: String(Number.isFinite(estimated) ? estimated : 0),
        unknownCount: unknownAssigned ? 0 : unknownCount
      });
      unknownAssigned = true;
    }
  }
  return result;
}
function normalizeCostReport(payload, groupBy) {
  if (!isRecord(payload)) {
    throw contractMismatch("成本报表不是对象", { received: typeof payload });
  }
  const truncated = payload.truncated === true || typeof payload.nextCursor === "string";
  if (truncated && payload.totalsComplete !== true) {
    throw contractMismatch("成本明细已分页，响应缺少完整 totals；拒绝把当前页冒充总额", {
      nextCursor: asString(payload.nextCursor),
      totalsComplete: payload.totalsComplete === true
    });
  }
  if (Array.isArray(payload.totals) && Array.isArray(payload.groups)) {
    const groupedTotals = payload.totals.some((item) => isRecord(item) && isRecord(item.byCurrency));
    const groupedGroups = payload.groups.some((item) => isRecord(item) && isRecord(item.byCurrency));
    return {
      asOf: asString(payload.asOf, (/* @__PURE__ */ new Date()).toISOString()),
      groupBy: payload.groupBy ?? groupBy,
      totals: groupedTotals ? flattenCostGroups(payload.totals, asNumber(payload.unknownCount), true) : payload.totals,
      groups: groupedGroups ? flattenCostGroups(payload.groups, asNumber(payload.pageUnknownCount)) : payload.groups,
      nextCursor: typeof payload.nextCursor === "string" ? payload.nextCursor : null
    };
  }
  if (!Array.isArray(payload.groups)) {
    throw contractMismatch("成本报表缺少 groups", { keys: Object.keys(payload) });
  }
  const totals = /* @__PURE__ */ new Map();
  const groups = [];
  const unknownCount = asNumber(payload.unknownCount);
  let unknownAssigned = false;
  for (const rawGroup of payload.groups) {
    if (!isRecord(rawGroup) || !isRecord(rawGroup.byCurrency)) continue;
    const key = asString(rawGroup.group, "unattributed");
    for (const [currency, rawBucket] of Object.entries(rawGroup.byCurrency)) {
      if (!isRecord(rawBucket)) continue;
      const billed = Number(rawBucket.billed ?? 0);
      const rated = Number(rawBucket.rated ?? 0);
      const estimated = Number(rawBucket.estimated ?? 0);
      const bucket = totals.get(currency) ?? { billed: 0, rated: 0, estimated: 0 };
      bucket.billed += Number.isFinite(billed) ? billed : 0;
      bucket.rated += Number.isFinite(rated) ? rated : 0;
      bucket.estimated += Number.isFinite(estimated) ? estimated : 0;
      totals.set(currency, bucket);
      groups.push({
        key,
        label: key,
        currency,
        billed: String(billed),
        rated: String(rated),
        estimated: String(estimated),
        unknownCount: unknownAssigned ? 0 : unknownCount
      });
      unknownAssigned = true;
    }
  }
  let firstCurrency = true;
  return {
    asOf: asString(payload.asOf, (/* @__PURE__ */ new Date()).toISOString()),
    groupBy: payload.groupBy ?? groupBy,
    totals: [...totals.entries()].map(([currency, bucket]) => {
      const entry = {
        key: currency,
        label: currency,
        currency,
        billed: String(bucket.billed),
        rated: String(bucket.rated),
        estimated: String(bucket.estimated),
        unknownCount: firstCurrency ? unknownCount : 0
      };
      firstCurrency = false;
      return entry;
    }),
    groups,
    nextCursor: typeof payload.nextCursor === "string" ? payload.nextCursor : null
  };
}
function extractSseFrames(buffer) {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const blocks = normalized.split("\n\n");
  const rest = blocks.pop() ?? "";
  const frames = [];
  for (const block of blocks) {
    if (block.trim() === "") continue;
    let id = null;
    let event = null;
    const dataLines = [];
    for (const line of block.split("\n")) {
      if (line.startsWith(":")) continue;
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "id") id = value;
      else if (field === "event") event = value;
      else if (field === "data") dataLines.push(value);
    }
    if (dataLines.length > 0) frames.push({ id, event, data: dataLines.join("\n") });
  }
  return { frames, rest };
}
function decodeEventFrame(frame, sessionId) {
  let raw;
  try {
    raw = JSON.parse(frame.data);
  } catch {
    return null;
  }
  if (!raw || typeof raw !== "object") return null;
  const value = raw;
  if (value.type === "message.delta") {
    return {
      kind: "delta",
      type: "message.delta",
      sessionId,
      bookId: typeof value.bookId === "string" ? value.bookId : null,
      messageId: String(value.messageId ?? ""),
      runId: typeof value.runId === "string" ? value.runId : null,
      text: String(value.text ?? "")
    };
  }
  const seq = frame.id !== null && frame.id !== "" ? Number(frame.id) : Number(value.seq);
  if (!Number.isFinite(seq) || seq <= 0) return null;
  return { ...value, kind: "persisted", seq };
}
var HttpTransport = class {
  constructor(options) {
    this.kind = "http";
    this.authToken = null;
    this.authTokenPromise = null;
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    this.tokenProvider = options.tokenProvider ?? null;
    this.fetchImpl = options.fetchImpl ?? fetch.bind(globalThis);
    this.reconnectBaseMs = Math.max(1, options.reconnectBaseMs ?? 1e3);
    this.reconnectMaxMs = Math.max(this.reconnectBaseMs, options.reconnectMaxMs ?? 3e4);
    this.requestTimeoutMs = Math.max(1, options.requestTimeoutMs ?? 3e4);
  }
  async fetchWithTimeout(url, init) {
    const controller = new AbortController();
    const upstream = init.signal ?? null;
    const forwardAbort = () => controller.abort(upstream?.reason);
    if (upstream?.aborted) forwardAbort();
    else upstream?.addEventListener("abort", forwardAbort, { once: true });
    let timer;
    const timeout = new Promise((_resolve, reject) => {
      timer = setTimeout(() => {
        const error = new WorkbenchApiError({
          code: "capability_unavailable",
          message: `HTTP 请求超时（${this.requestTimeoutMs}ms）`,
          retryable: true,
          details: { timeoutMs: this.requestTimeoutMs },
          opId: null
        });
        controller.abort(error);
        reject(error);
      }, this.requestTimeoutMs);
    });
    try {
      return await Promise.race([
        this.fetchImpl(url, { ...init, signal: controller.signal }),
        timeout
      ]);
    } finally {
      if (timer !== void 0) clearTimeout(timer);
      upstream?.removeEventListener("abort", forwardAbort);
    }
  }
  /**
   * tokenProvider 未配置时，从宿主的 loopback 会话入口取作者令牌并缓存。
   * 取不到时返回明确 403，而不是让每个路由各自 403 后静默失败。
   */
  async resolveToken() {
    if (this.tokenProvider) {
      const token = await this.tokenProvider();
      return token || null;
    }
    if (this.authToken) return this.authToken;
    if (!this.authTokenPromise) {
      this.authTokenPromise = (async () => {
        const response = await this.fetchWithTimeout(`${this.baseUrl}/api/v1/auth/session`, {
          method: "GET",
          headers: { Accept: "application/json" }
        });
        let body = null;
        try {
          body = await response.json();
        } catch {
          body = null;
        }
        if (!response.ok) {
          throw new WorkbenchApiError(
            {
              code: "forbidden",
              message: `无法取得作者会话令牌（HTTP ${response.status}）`,
              retryable: false,
              details: { status: response.status, path: "/api/v1/auth/session" },
              opId: null
            },
            response.status
          );
        }
        const token = isRecord(body) && typeof body.token === "string" ? body.token : "";
        if (!token) {
          throw new WorkbenchApiError(
            {
              code: "forbidden",
              message: "作者会话入口没有返回 token",
              retryable: false,
              details: { path: "/api/v1/auth/session" },
              opId: null
            },
            response.status
          );
        }
        this.authToken = token;
        return token;
      })().finally(() => {
        this.authTokenPromise = null;
      });
    }
    return this.authTokenPromise;
  }
  async headers(extra = {}) {
    const headers = { Accept: "application/json", "X-Novel-Helper": "1", ...extra };
    const hasAuthorHeader = Object.keys(extra).some((key) => key.toLowerCase() === "x-author-channel");
    const token = hasAuthorHeader && !this.tokenProvider ? null : await this.resolveToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    return headers;
  }
  async request(path, init, opId = null, allowTokenRefresh = true) {
    const headers = await this.headers({
      "Content-Type": "application/json",
      ...init.headers
    });
    const response = await this.fetchWithTimeout(`${this.baseUrl}${path}`, { ...init, headers });
    if (!response.ok) {
      let body = null;
      try {
        body = await response.json();
      } catch {
        body = null;
      }
      const explicitAuthor = Object.keys(init.headers ?? {}).some((key) => key.toLowerCase() === "x-author-channel");
      if (response.status === 403 && allowTokenRefresh && !this.tokenProvider && !explicitAuthor) {
        this.authToken = null;
        return this.request(path, init, opId, false);
      }
      throw new WorkbenchApiError(parseErrorEnvelope(body, response.status, opId), response.status);
    }
    if (response.status === 204) return void 0;
    return await response.json();
  }
  async createSession(input) {
    const raw = await this.request("/api/v1/sessions", {
      method: "POST",
      body: JSON.stringify(input)
    });
    if (!isRecord(raw) || typeof raw.sessionId !== "string") {
      throw contractMismatch("创建会话返回结构不符合契约", { received: raw });
    }
    return {
      sessionId: raw.sessionId,
      scope: raw.scope === "workspace" ? "workspace" : "book",
      bookId: typeof raw.bookId === "string" ? raw.bookId : null,
      label: asString(raw.label),
      sessionRev: sessionRevOf(raw)
    };
  }
  async listBooks() {
    const raw = await this.request("/api/v1/books", { method: "GET" });
    const items = Array.isArray(raw) ? raw : isRecord(raw) && Array.isArray(raw.books) ? raw.books : null;
    if (items === null) {
      throw contractMismatch("GET /books 必须返回数组或 {books: []}", {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw
      });
    }
    return items.map((item, index) => {
      if (!isRecord(item) || typeof item.bookId !== "string" || typeof item.title !== "string") {
        throw contractMismatch("书籍条目缺少 bookId/title", { index, received: item });
      }
      return {
        bookId: item.bookId,
        title: item.title,
        updatedAt: asString(item.updatedAt),
        chapterCount: asNumber(item.chapterCount),
        legacyAlias: typeof item.legacyAlias === "string" ? item.legacyAlias : null
      };
    });
  }
  async createBook(input) {
    const raw = await this.request("/api/v1/books", {
      method: "POST",
      body: JSON.stringify({ title: input.title })
    });
    if (!isRecord(raw) || typeof raw.bookId !== "string" || typeof raw.title !== "string") {
      throw contractMismatch("POST /books 必须返回 {bookId,title}", {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw
      });
    }
    return {
      bookId: raw.bookId,
      title: raw.title,
      updatedAt: asString(raw.updatedAt),
      chapterCount: asNumber(raw.chapterCount),
      legacyAlias: typeof raw.legacyAlias === "string" ? raw.legacyAlias : null
    };
  }
  async submitTurn(sessionId, input) {
    const raw = await this.request(`/api/v1/sessions/${encodeURIComponent(sessionId)}/turns`, {
      method: "POST",
      body: JSON.stringify(input)
    });
    if (!isRecord(raw) || typeof raw.runId !== "string" || typeof raw.messageId !== "string") {
      throw contractMismatch("POST /turns 必须返回 runId/messageId", {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw
      });
    }
    return {
      runId: raw.runId,
      messageId: raw.messageId,
      sessionRev: asNumber(raw.sessionRev),
      state: typeof raw.state === "string" ? raw.state : void 0,
      finalText: typeof raw.finalText === "string" ? raw.finalText : void 0
    };
  }
  controlRun(runId, input) {
    return this.request(`/api/v1/runs/${encodeURIComponent(runId)}/controls`, {
      method: "POST",
      body: JSON.stringify(input)
    });
  }
  async decideApproval(approvalId, input, extraHeaders = {}) {
    const nonce = input.nonce ?? input.challenge;
    const body = {
      ...input,
      decision: input.decision === "deny" ? "deny" : "allow",
      ...nonce ? { nonce } : {}
    };
    const headers = { ...extraHeaders };
    if (!Object.keys(headers).some((key) => key.toLowerCase() === "x-author-channel")) {
      const token = await this.resolveToken();
      if (token) headers["X-Author-Channel"] = token;
    }
    return this.request(`/api/v1/approvals/${encodeURIComponent(approvalId)}/decision`, {
      method: "POST",
      headers,
      body: JSON.stringify(body)
    }).then((raw) => {
      const record = isRecord(raw) ? raw : {};
      const denied = record.decision === "deny";
      return {
        approvalId: asString(record.approvalId, approvalId),
        decision: denied ? "deny" : input.decision,
        scopeChoice: record.scopeChoice === "book" || record.scopeChoice === "tool" || record.scopeChoice === "job" ? record.scopeChoice : input.scopeChoice,
        policyRev: asNumber(record.policyRev, input.expectedPolicyRev + 1),
        receiptId: asString(record.receiptId, `receipt-${approvalId}`),
        decidedAt: asString(record.decidedAt, (/* @__PURE__ */ new Date()).toISOString())
      };
    });
  }
  async getSnapshot(sessionId) {
    const raw = await this.request(`/api/v1/sessions/${encodeURIComponent(sessionId)}/snapshot`, {
      method: "GET"
    });
    return normalizeSnapshot(raw);
  }
  subscribeEvents(sessionId, cursor, onEvent, onError) {
    const controller = new AbortController();
    let closed = false;
    let lastSeq = Math.max(0, Math.trunc(cursor));
    let retries = 0;
    let timer = null;
    const readOnce = async () => {
      const headers = await this.headers({
        Accept: "text/event-stream",
        "Last-Event-ID": String(lastSeq)
      });
      const response = await this.fetchImpl(
        `${this.baseUrl}/api/v1/sessions/${encodeURIComponent(sessionId)}/events?after=${lastSeq}`,
        { method: "GET", headers, signal: controller.signal }
      );
      if (!response.ok || !response.body) {
        let body = null;
        try {
          body = await response.json();
        } catch {
          body = null;
        }
        throw new WorkbenchApiError(parseErrorEnvelope(body, response.status), response.status);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      for (; ; ) {
        const { value, done } = await reader.read();
        if (done) return;
        buffer += decoder.decode(value, { stream: true });
        const { frames, rest } = extractSseFrames(buffer);
        buffer = rest;
        for (const frame of frames) {
          const event = decodeEventFrame(frame, sessionId);
          if (!event) continue;
          if (event.kind === "persisted" && event.seq > lastSeq) lastSeq = event.seq;
          retries = 0;
          onEvent(event);
        }
      }
    };
    const run = async () => {
      while (!closed) {
        try {
          await readOnce();
          retries = 0;
        } catch (error) {
          if (closed || controller.signal.aborted) return;
          const api = toWorkbenchError(error);
          onError?.(api);
          if (!api.retryable) return;
        }
        if (closed) return;
        const delay = Math.min(this.reconnectMaxMs, this.reconnectBaseMs * 2 ** retries);
        retries += 1;
        await new Promise((resolve) => {
          timer = setTimeout(resolve, delay);
        });
        timer = null;
        if (closed) return;
      }
    };
    void run();
    return () => {
      closed = true;
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      controller.abort();
    };
  }
  async getCapabilities() {
    const raw = await this.request("/api/v1/capabilities", { method: "GET" });
    if (!isRecord(raw)) {
      throw contractMismatch("能力描述不是对象", { received: typeof raw });
    }
    const available = isRecord(raw.available) ? raw.available : {};
    const pricing = isRecord(raw.pricing) ? raw.pricing : {};
    const providers = Array.isArray(pricing.providers) ? pricing.providers : [];
    return {
      contractMajor: asNumber(raw.contractMajor, 1),
      buildId: asString(raw.buildId, "unavailable"),
      generation: asString(raw.generation, "unavailable"),
      hostVersion: asString(raw.hostVersion, "unavailable"),
      available: {
        models: Boolean(available.models && available.models !== "unavailable"),
        search: Boolean(available.search && available.search !== "unavailable"),
        authorChannel: Boolean(available.authorChannel),
        protectedInput: Boolean(available.protectedInput),
        filePicker: Boolean(available.filePicker),
        notifications: Boolean(available.notifications)
      },
      degraded: Array.isArray(raw.degraded) ? raw.degraded : [],
      pricing: {
        providers: providers.filter(isRecord).map((provider) => ({
          providerId: asString(provider.providerId),
          label: asString(provider.label, asString(provider.providerId)),
          models: (Array.isArray(provider.models) ? provider.models : []).filter(isRecord).map((model) => ({
            modelId: asString(model.modelId),
            label: asString(model.label, asString(model.modelId)),
            hasPriceHistory: Boolean(model.hasPriceHistory),
            ...typeof model.priceRev === "number" ? { priceRev: model.priceRev } : {}
          }))
        }))
      }
    };
  }
  getCosts(query) {
    const params = new URLSearchParams();
    if (query.bookId) params.set("bookId", query.bookId);
    if (query.chapterId) params.set("chapterId", query.chapterId);
    if (query.from) params.set("fromUtc", query.from);
    if (query.to) params.set("toUtc", query.to);
    if (query.tz) params.set("tz", query.tz);
    params.set("limit", String(query.limit ?? 5e3));
    if (query.cursor) params.set("cursor", query.cursor);
    params.set("groupBy", query.groupBy);
    return this.request(`/api/v1/costs?${params.toString()}`, { method: "GET" }).then(
      (raw) => normalizeCostReport(raw, query.groupBy)
    );
  }
  async upsertPrice(providerId, input) {
    const raw = await this.request(`/api/v1/providers/${encodeURIComponent(providerId)}/prices`, {
      method: "PUT",
      body: JSON.stringify(input)
    }, input.opId);
    const record = isRecord(raw) ? raw : {};
    const rev = asNumber(record.rev, input.expectedRev + 1);
    return {
      priceId: asString(record.priceId),
      providerId: asString(record.providerId, providerId),
      modelId: asString(record.modelId, input.modelId),
      rev,
      saved: asNumber(record.saved, 1),
      backfilled: asNumber(record.backfilled, 0),
      missing: asNumber(record.missing, 0),
      failures: Array.isArray(record.failures) ? record.failures : [],
      message: asString(record.message, `已保存 1 条；补算 0 条；仍缺 0 条`)
    };
  }
  async listGrants(bookId) {
    const query = bookId ? `?bookId=${encodeURIComponent(bookId)}` : "";
    const raw = await this.request(`/api/v1/grants${query}`, { method: "GET" });
    const items = Array.isArray(raw) ? raw : isRecord(raw) && Array.isArray(raw.grants) ? raw.grants : null;
    if (items === null) {
      throw contractMismatch("GET /grants 必须返回数组或 {grants: []}", {
        received: isRecord(raw) ? Object.keys(raw) : typeof raw
      });
    }
    return items;
  }
  async revokeGrant(grantId, input) {
    const raw = await this.request(`/api/v1/grants/${encodeURIComponent(grantId)}/revoke`, {
      method: "POST",
      body: JSON.stringify(input)
    }, input.opId);
    const record = isRecord(raw) ? raw : {};
    return {
      grantId: asString(record.grantId, grantId),
      subject: asString(record.subject),
      effect: record.effect === "deny" ? "deny" : "allow",
      toolPattern: asString(record.toolPattern),
      riskCeiling: "R0",
      scope: isRecord(record.scope) ? record.scope : { workspaceId: "" },
      constraints: {},
      expiresAt: typeof record.expiresAt === "string" ? record.expiresAt : null,
      usesRemaining: null,
      policyRev: asNumber(record.policyRev, input.expectedPolicyRev + 1),
      revokedAt: record.revoked === false ? null : (/* @__PURE__ */ new Date()).toISOString()
    };
  }
  commitChapter(input) {
    return this.request(
      `/api/v1/books/${encodeURIComponent(input.bookId)}/chapters/${encodeURIComponent(input.chapterId)}/commits`,
      { method: "POST", body: JSON.stringify(input) },
      input.opId
    );
  }
};

// src/store.ts
function newId(prefix) {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
    return `${prefix}-${cryptoApi.randomUUID()}`;
  }
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}
function layoutModeFor(width) {
  if (width >= 960) return "wide";
  if (width >= 600) return "medium";
  return "narrow";
}
var WorkbenchStore = class {
  constructor(transport, options = {}) {
    this.listeners = /* @__PURE__ */ new Set();
    this.unsubscribeEvents = null;
    this.sessionIds = /* @__PURE__ */ new Map();
    this.activation = 0;
    this.pendingByBook = /* @__PURE__ */ new Map();
    this.destroyed = false;
    this.getState = () => this.state;
    this.subscribe = (listener) => {
      this.listeners.add(listener);
      return () => this.listeners.delete(listener);
    };
    this.dispatch = (action) => {
      const next = reducer(this.state, action);
      if (next === this.state) return;
      this.state = next;
      for (const listener of this.listeners) listener();
    };
    this.transport = transport;
    this.options = options;
    this.state = initialState();
  }
  meta(bookId = this.state.project.currentBookId) {
    const sessionId = this.state.project.sessionId;
    if (!sessionId) return null;
    return { sessionId, bookId, generation: this.state.project.generation };
  }
  async bootstrap() {
    this.dispatch({ type: "BOOT_START" });
    try {
      const [capabilities, books] = await Promise.all([
        this.transport.getCapabilities(),
        this.transport.listBooks()
      ]);
      this.dispatch({ type: "BOOKS_LOADED", books, capabilities });
      if (books.length === 0) {
        this.dispatch({ type: "NOTICE", text: "还没有作品。可以在对话里说“新开一本……”。", tone: "info" });
        return;
      }
      const preferred = this.options.initialBookId;
      const bookId = preferred && books.some((book) => book.bookId === preferred) ? preferred : books[0]?.bookId ?? null;
      if (bookId) await this.activateBook(bookId);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: "BOOT_FAILED", error: errorText(api) });
    }
  }
  /** First-run path: create a book from the empty workbench and activate it. */
  async createBook(title) {
    const name = title.trim();
    if (!name) {
      this.dispatch({ type: "NOTICE", text: "作品名不能为空", tone: "error" });
      return;
    }
    if (!this.transport.createBook) {
      this.dispatch({ type: "NOTICE", text: "当前宿主不支持新建作品", tone: "error" });
      return;
    }
    try {
      const book = await this.transport.createBook({ title: name });
      this.dispatch({
        type: "BOOKS_LOADED",
        books: [...this.state.project.books.filter((item) => item.bookId !== book.bookId), book],
        capabilities: this.state.project.capabilities ?? EMPTY_CAPABILITIES
      });
      await this.activateBook(book.bookId);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: "NOTICE", text: errorText(api), tone: "error" });
    }
  }
  async selectBook(bookId) {
    if (bookId === this.state.project.currentBookId && this.state.project.sessionId) return;
    if (this.state.canvas.open && this.state.canvas.dirty) {
      this.dispatch({ type: "OVERLAY_OPEN", overlay: { kind: "book-switch-confirm", bookId } });
      return;
    }
    await this.activateBook(bookId);
  }
  /** 作者在“切书会丢弃未保存画布修改”确认框里确认后继续。 */
  async confirmBookSwitch(bookId) {
    const top = this.state.overlays[this.state.overlays.length - 1];
    if (top?.kind === "book-switch-confirm") this.dispatch({ type: "OVERLAY_CLOSE_TOP" });
    await this.activateBook(bookId);
  }
  stopEvents() {
    if (this.unsubscribeEvents) {
      this.unsubscribeEvents();
      this.unsubscribeEvents = null;
    }
  }
  async activateBook(bookId) {
    const generation = ++this.activation;
    this.stopEvents();
    this.dispatch({ type: "BOOK_ACTIVATED", bookId, session: null, generation });
    if (this.destroyed) return;
    let sessionId = this.sessionIds.get(bookId) ?? this.options.loadSessionId?.(bookId) ?? null;
    let session = sessionId ? { sessionId, scope: "book", bookId, label: "码章鲸", sessionRev: 0 } : null;
    try {
      if (!session) {
        session = await this.transport.createSession({
          scope: "book",
          bookId,
          clientRequestId: newId("session"),
          label: "码章鲸"
        });
      }
      if (generation !== this.activation || this.destroyed) return;
      if (session.bookId !== null && session.bookId !== bookId) {
        throw new WorkbenchApiError({
          code: "forbidden",
          message: "会话不属于当前作品",
          retryable: false,
          details: { bookId, sessionBookId: session.bookId },
          opId: null
        });
      }
      sessionId = session.sessionId;
      this.sessionIds.set(bookId, sessionId);
      this.options.saveSessionId?.(bookId, sessionId);
      this.dispatch({ type: "SESSION_ACTIVATED", session });
      let snapshot;
      try {
        snapshot = await this.loadSnapshot(session.sessionId);
      } catch (error) {
        const api = toWorkbenchError(error);
        if (api.code !== "not_found" && api.code !== "forbidden") throw api;
        this.sessionIds.delete(bookId);
        const fresh = await this.transport.createSession({
          scope: "book",
          bookId,
          clientRequestId: newId("session"),
          label: "码章鲸"
        });
        if (generation !== this.activation || this.destroyed) return;
        this.sessionIds.set(bookId, fresh.sessionId);
        this.options.saveSessionId?.(bookId, fresh.sessionId);
        this.dispatch({ type: "SESSION_ACTIVATED", session: fresh });
        snapshot = await this.loadSnapshot(fresh.sessionId);
      }
      if (generation !== this.activation || this.destroyed) return;
      const meta = this.meta(bookId);
      if (!meta) return;
      this.dispatch({ type: "SNAPSHOT", snapshot, meta });
      this.subscribeStream(meta, snapshot.asOfSeq);
      void this.loadGrants();
      void this.loadCosts();
    } catch (error) {
      if (generation !== this.activation || this.destroyed) return;
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: "NOTICE", text: errorText(api), tone: "error" });
    }
  }
  async loadSnapshot(sessionId) {
    return this.transport.getSnapshot(sessionId);
  }
  subscribeStream(meta, cursor) {
    this.stopEvents();
    let lastSeq = cursor;
    this.unsubscribeEvents = this.transport.subscribeEvents(
      meta.sessionId,
      cursor,
      (event) => {
        if (event.kind === "persisted") lastSeq = Math.max(lastSeq, event.seq);
        let bookId = meta.bookId;
        if (event.kind === "persisted" && event.bookId !== null) bookId = event.bookId;
        this.dispatch({
          type: "EVENT",
          event,
          meta: { ...meta, bookId }
        });
      },
      (error) => {
        if (this.destroyed) return;
        if (!isMetaCurrent(this.state, meta)) return;
        if (error.code === "resync_required") {
          void this.resync(meta);
          return;
        }
        this.dispatch({ type: "NOTICE", text: errorText(error), tone: "error" });
      }
    );
  }
  async resync(meta) {
    if (!isMetaCurrent(this.state, meta)) return;
    this.dispatch({ type: "TIMELINE_LOADING" });
    try {
      const snapshot = await this.loadSnapshot(meta.sessionId);
      if (!isMetaCurrent(this.state, meta)) return;
      this.dispatch({ type: "SNAPSHOT", snapshot, meta });
      this.subscribeStream(meta, snapshot.asOfSeq);
    } catch (error) {
      this.dispatch({ type: "TIMELINE_ERROR", error: errorText(toWorkbenchError(error)), meta });
    }
  }
  async submitTurn(textOverride) {
    const { currentBookId } = this.state.project;
    const meta = this.meta();
    if (!currentBookId || !meta) return;
    const draft = this.state.drafts[currentBookId] ?? EMPTY_DRAFT(currentBookId);
    const text = (textOverride ?? draft.text).trim();
    if (!text) return;
    if (this.pendingByBook.has(currentBookId)) return;
    const clientMessageId = newId("msg");
    this.pendingByBook.set(currentBookId, clientMessageId);
    const selectionTarget = this.state.canvas.open ? this.state.canvas.target : null;
    const fromDraft = textOverride === void 0;
    const selection = fromDraft && draft.selectedText && selectionTarget && selectionTarget.bookId === currentBookId ? {
      text: draft.selectedText,
      resourceId: selectionTarget.resourceId,
      versionId: selectionTarget.versionId
    } : void 0;
    const optimistic = {
      messageId: `local:${clientMessageId}`,
      clientMessageId,
      role: "user",
      text,
      seq: 0,
      createdAt: (/* @__PURE__ */ new Date()).toISOString(),
      status: "pending",
      opId: null,
      cards: []
    };
    this.dispatch({ type: "OPTIMISTIC", message: optimistic, meta });
    if (fromDraft) this.dispatch({ type: "DRAFT_CLEAR", bookId: currentBookId });
    const input = {
      clientMessageId,
      text,
      attachmentRefs: fromDraft ? draft.attachments.map((attachment) => attachment.ref) : [],
      expectedSessionRev: this.state.project.sessionRev,
      ...selection ? { selection } : {}
    };
    try {
      const accepted = await this.transport.submitTurn(meta.sessionId, input);
      this.dispatch({
        type: "TURN_ACK",
        clientMessageId,
        messageId: accepted.messageId,
        runId: accepted.runId,
        sessionRev: accepted.sessionRev,
        finalText: accepted.finalText,
        meta
      });
      void this.resync(meta);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({
        type: "TURN_FAILED",
        clientMessageId,
        matchText: text,
        error: errorText(api),
        meta
      });
    } finally {
      if (this.pendingByBook.get(currentBookId) === clientMessageId) {
        this.pendingByBook.delete(currentBookId);
      }
    }
  }
  async decideApproval(approvalId, decision, scopeChoice) {
    const meta = this.meta();
    const approval = this.state.approvals[approvalId];
    if (!meta || !approval || approval.status !== "pending") return;
    this.dispatch({ type: "APPROVAL_SUBMITTING", approvalId });
    try {
      const receipt = await this.transport.decideApproval(approvalId, {
        decision,
        scopeChoice,
        expectedPolicyRev: approval.policyRev
      });
      this.dispatch({ type: "APPROVAL_DECIDED", receipt, meta });
      void this.resync(meta);
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: "APPROVAL_SUBMITTING", approvalId: null });
      this.dispatch({ type: "NOTICE", text: errorText(api), tone: "error" });
      if (api.code === "stale_approval") void this.resync(meta);
    }
  }
  async controlRun(action, amendment) {
    const meta = this.meta();
    const run = this.state.activeRun.run;
    if (!meta || !run) return;
    this.dispatch({ type: "RUN_CONTROL_SUBMITTING", value: true });
    try {
      const receipt = await this.transport.controlRun(run.runId, {
        opId: newId("op"),
        expectedRev: run.rev,
        action,
        ...amendment ? { amendment } : {}
      });
      this.dispatch({ type: "RUN_CONTROL_DONE", receipt, meta });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.options.onError?.(api);
      this.dispatch({ type: "RUN_CONTROL_SUBMITTING", value: false });
      this.dispatch({ type: "NOTICE", text: errorText(api), tone: "error" });
    }
  }
  /** 用户从消息卡片/画布入口打开；未保存草稿或固定画布先确认。 */
  openCanvas(target) {
    const meta = this.meta();
    if (!meta) return;
    const key = `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ""}`;
    const current = this.state.canvas.target;
    const currentKey = current ? `${current.kind}:${current.bookId}:${current.resourceId}:${current.versionId ?? ""}` : null;
    if (this.state.canvas.open && this.state.canvas.dirty && key !== currentKey) {
      this.dispatch({ type: "OVERLAY_OPEN", overlay: { kind: "canvas-open-confirm", target } });
      return;
    }
    this.dispatch({
      type: "CANVAS_OPEN",
      target,
      mode: "manual",
      resource: this.state.canvasResources[key] ?? null,
      meta
    });
  }
  takeDeferredCanvas() {
    const meta = this.meta();
    if (!meta) return;
    this.dispatch({ type: "CANVAS_DEFERRED_TAKE", meta });
  }
  closeCanvas() {
    if (this.state.canvas.open && this.state.canvas.dirty) {
      this.dispatch({ type: "OVERLAY_OPEN", overlay: { kind: "canvas-close-confirm" } });
      return;
    }
    this.dispatch({ type: "CANVAS_CLOSE" });
  }
  forceCloseCanvas() {
    this.dispatch({ type: "CANVAS_CLOSE" });
    this.dispatch({ type: "OVERLAY_CLOSE_ALL" });
  }
  confirmCanvasOpen(target) {
    const meta = this.meta();
    if (!meta) return;
    const key = `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ""}`;
    this.dispatch({
      type: "CANVAS_OPEN",
      target,
      mode: "manual",
      resource: this.state.canvasResources[key] ?? null,
      meta
    });
    this.dispatch({ type: "OVERLAY_CLOSE_TOP" });
  }
  togglePin() {
    this.dispatch({ type: "CANVAS_PIN", pinned: !this.state.canvas.pinned });
  }
  editCanvas(text) {
    this.dispatch({ type: "CANVAS_EDIT", text });
  }
  async saveCanvas() {
    const target = this.state.canvas.target;
    if (!target || target.kind !== "chapter" || !this.transport.commitChapter) {
      this.dispatch({
        type: "NOTICE",
        text: "当前宿主未提供版本提交通道，草稿仅保留在本机界面。",
        tone: "warn"
      });
      return;
    }
    const resource = this.state.canvasResources[`${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ""}`];
    if (!resource || resource.kind !== "chapter") return;
    const key = `${target.kind}:${target.bookId}:${target.resourceId}:${target.versionId ?? ""}`;
    const draft = this.state.canvasDrafts[key];
    try {
      const receipt = await this.transport.commitChapter({
        bookId: target.bookId,
        chapterId: resource.resourceId,
        opId: newId("op"),
        expectedVersionId: resource.versionId,
        draftEpoch: draft?.epoch ?? 0,
        text: draft?.text ?? resource.content
      });
      this.dispatch({ type: "CANVAS_SAVED", versionId: receipt.versionId });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.dispatch({ type: "NOTICE", text: errorText(api), tone: "error" });
    }
  }
  setDraft(text) {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return;
    this.dispatch({ type: "DRAFT_CHANGED", bookId, text });
  }
  setSelectedText(text) {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return;
    this.dispatch({ type: "DRAFT_CHANGED", bookId, selectedText: text });
  }
  setAttachments(attachments) {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return;
    this.dispatch({ type: "DRAFT_CHANGED", bookId, attachments });
  }
  draftForCurrentBook() {
    const bookId = this.state.project.currentBookId;
    if (!bookId) return EMPTY_DRAFT("");
    return this.state.drafts[bookId] ?? EMPTY_DRAFT(bookId);
  }
  setLayout(width) {
    const mode = layoutModeFor(width);
    if (this.state.layout.width === width && this.state.layout.mode === mode) return;
    this.dispatch({ type: "LAYOUT", width, mode });
  }
  setSplit(split) {
    this.dispatch({ type: "SPLIT", split });
  }
  setSlot(slot) {
    this.dispatch({ type: "SLOT", slot });
  }
  mobileBack() {
    this.dispatch({ type: "MOBILE_CANVAS", open: false });
    this.dispatch({ type: "CANVAS_CLOSE" });
  }
  openSettings(tab = "models") {
    this.dispatch({ type: "OVERLAY_OPEN", overlay: { kind: "settings", tab } });
    this.dispatch({ type: "SETTINGS_TAB", tab });
    if (tab === "permissions") void this.loadGrants();
  }
  closeOverlay() {
    this.dispatch({ type: "OVERLAY_CLOSE_TOP" });
  }
  setSettingsTab(tab) {
    this.dispatch({ type: "SETTINGS_TAB", tab });
    if (tab === "permissions") void this.loadGrants();
  }
  requestRevoke(grant) {
    this.dispatch({
      type: "OVERLAY_OPEN",
      overlay: { kind: "revoke-confirm", grantId: grant.grantId, grantLabel: grant.toolPattern }
    });
  }
  async confirmRevoke(grantId) {
    const grant = this.state.settings.grants.find((item) => item.grantId === grantId);
    if (!grant) return;
    this.dispatch({ type: "OVERLAY_CLOSE_TOP" });
    this.dispatch({ type: "GRANT_REVOKING", grantId });
    try {
      const updated = await this.transport.revokeGrant(grantId, {
        opId: newId("op"),
        expectedPolicyRev: grant.policyRev
      });
      const merged = {
        ...grant,
        ...updated,
        grantId,
        toolPattern: updated.toolPattern || grant.toolPattern,
        scope: updated.scope && Object.keys(updated.scope).length > 0 ? updated.scope : grant.scope,
        revokedAt: updated.revokedAt ?? (/* @__PURE__ */ new Date()).toISOString()
      };
      this.dispatch({ type: "GRANT_REVOKED", grant: merged });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.dispatch({ type: "GRANT_REVOKING", grantId: null });
      this.dispatch({ type: "NOTICE", text: errorText(api), tone: "error" });
    }
  }
  async loadGrants() {
    const bookId = this.state.project.currentBookId ?? void 0;
    const generation = this.state.project.generation;
    this.dispatch({ type: "GRANTS_LOADING" });
    try {
      const grants = await this.transport.listGrants(bookId);
      if (this.state.project.generation !== generation || (this.state.project.currentBookId ?? void 0) !== bookId) {
        return;
      }
      const visible = bookId ? grants.filter((grant) => grant.scope?.bookId === bookId) : grants;
      this.dispatch({ type: "GRANTS_LOADED", grants: visible });
    } catch (error) {
      this.dispatch({ type: "GRANTS_ERROR", error: errorText(toWorkbenchError(error)) });
    }
  }
  async loadCosts(query) {
    const next = query ?? this.state.settings.costQuery;
    const bookId = this.state.project.currentBookId;
    const generation = this.state.project.generation;
    if (query) this.dispatch({ type: "COST_QUERY", query });
    this.dispatch({ type: "COSTS_LOADING" });
    try {
      const report = await this.transport.getCosts({
        ...next,
        ...bookId ? { bookId } : {}
      });
      if (this.state.project.generation !== generation || this.state.project.currentBookId !== bookId) {
        return;
      }
      this.dispatch({ type: "COSTS_LOADED", report });
    } catch (error) {
      this.dispatch({ type: "COSTS_ERROR", error: errorText(toWorkbenchError(error)) });
    }
  }
  async savePrice(providerId, input) {
    this.dispatch({ type: "PRICE_SAVING", value: true });
    try {
      const receipt = await this.transport.upsertPrice(providerId, { ...input, opId: newId("op") });
      this.dispatch({ type: "PRICE_RECEIPT", receipt, error: null });
      this.dispatch({ type: "NOTICE", text: receipt.message, tone: "success" });
      const capabilities = await this.transport.getCapabilities();
      this.dispatch({ type: "CAPABILITIES", capabilities });
    } catch (error) {
      const api = toWorkbenchError(error);
      this.dispatch({ type: "PRICE_RECEIPT", receipt: null, error: errorText(api) });
    }
  }
  markBriefRead() {
    this.dispatch({ type: "BRIEF_READ", briefId: "" });
  }
  notify(text, tone = "info") {
    this.dispatch({ type: "NOTICE", text, tone });
  }
  overlay() {
    return this.state.overlays[this.state.overlays.length - 1] ?? null;
  }
  destroy() {
    this.destroyed = true;
    this.activation += 1;
    this.stopEvents();
    this.listeners.clear();
  }
};

// src/fakeTransport.ts
function clone(value) {
  return structuredClone(value);
}
function isoNow() {
  return (/* @__PURE__ */ new Date()).toISOString();
}
var FakeTransport = class {
  constructor(world, options = {}) {
    this.kind = "fake";
    this.states = /* @__PURE__ */ new Map();
    this.sessionByBook = /* @__PURE__ */ new Map();
    this.dedupe = /* @__PURE__ */ new Map();
    this.listeners = /* @__PURE__ */ new Map();
    this.hold = false;
    this.heldResolvers = [];
    this.counter = 0;
    this.priceRev = 1;
    this.modelPriceRevs = /* @__PURE__ */ new Map();
    this.chapterVersion = 1;
    this.stats = {
      turns: 0,
      modelDecisionAttempts: 0,
      approvalDecisions: 0,
      priceSaves: 0,
      grantRevokes: 0
    };
    this.world = clone(world);
    this.authorToken = options.authorToken ?? `author-${Math.random().toString(36).slice(2)}`;
    this.now = options.now ?? isoNow;
    this.latencyMs = options.latencyMs ?? world.latencyMs ?? 0;
    for (const seed of this.world.seeds) {
      this.states.set(seed.session.sessionId, {
        session: clone(seed.session),
        messages: clone(seed.snapshot.messages),
        run: clone(seed.snapshot.run),
        approvals: Object.fromEntries(seed.snapshot.approvals.map((item) => [item.approvalId, clone(item)])),
        resources: clone(seed.snapshot.resources),
        events: [],
        lastSeq: seed.snapshot.asOfSeq
      });
      if (seed.session.bookId) this.sessionByBook.set(seed.session.bookId, clone(seed.session));
    }
    for (const provider of this.world.capabilities.pricing.providers) {
      for (const model of provider.models) {
        this.modelPriceRevs.set(`${provider.providerId}:${model.modelId}`, model.priceRev ?? (model.hasPriceHistory ? 1 : 0));
      }
    }
  }
  async createSession(input) {
    if (input.scope === "book" && input.bookId) {
      const existing = this.sessionByBook.get(input.bookId);
      if (existing) return clone(existing);
      const session2 = {
        sessionId: `sess-${input.bookId}`,
        scope: "book",
        bookId: input.bookId,
        label: input.label,
        sessionRev: 1
      };
      this.sessionByBook.set(input.bookId, session2);
      this.states.set(session2.sessionId, {
        session: session2,
        messages: [],
        run: null,
        approvals: {},
        resources: {},
        events: [],
        lastSeq: 0
      });
      return clone(session2);
    }
    const session = {
      sessionId: `sess-workspace-${this.counter++}`,
      scope: "workspace",
      bookId: null,
      label: input.label,
      sessionRev: 1
    };
    return clone(session);
  }
  async listBooks() {
    return clone(this.world.books);
  }
  state(sessionId) {
    const state = this.states.get(sessionId);
    if (!state) {
      throw new WorkbenchApiError({
        code: "not_found",
        message: "会话不存在",
        retryable: false,
        details: { sessionId },
        opId: null
      });
    }
    return state;
  }
  async getSnapshot(sessionId) {
    const state = this.state(sessionId);
    return {
      sessionId,
      scope: state.session.scope,
      bookId: state.session.bookId,
      sessionRev: state.session.sessionRev,
      asOfSeq: state.lastSeq,
      messages: clone(state.messages),
      run: clone(state.run),
      approvals: Object.values(state.approvals).map((item) => clone(item)),
      resources: clone(state.resources)
    };
  }
  emit(sessionId, event) {
    const state = this.states.get(sessionId);
    if (!state) return;
    state.lastSeq += 1;
    const base = {
      kind: "persisted",
      seq: state.lastSeq,
      eventId: `evt-${sessionId}-${state.lastSeq}`,
      sessionId,
      bookId: event.bookId ?? state.session.bookId,
      occurredAt: this.now(),
      runId: event.runId,
      opId: event.opId
    };
    const full = { ...event, ...base };
    state.events.push(full);
    const listeners = this.listeners.get(sessionId);
    if (listeners) {
      for (const listener of listeners) listener(clone(full));
    }
  }
  later(fn) {
    if (this.latencyMs <= 0) {
      queueMicrotask(fn);
    } else {
      setTimeout(fn, this.latencyMs);
    }
  }
  async submitTurn(sessionId, input) {
    const state = this.state(sessionId);
    const key = `${sessionId}\0${input.clientMessageId}`;
    const digest = JSON.stringify({
      text: input.text,
      attachmentRefs: input.attachmentRefs,
      selection: input.selection ?? null
    });
    const known = this.dedupe.get(key);
    if (known) {
      if (known.digest !== digest) {
        throw new WorkbenchApiError({
          code: "idempotency_conflict",
          message: "同一 clientMessageId 提交了不同内容",
          retryable: false,
          details: { clientMessageId: input.clientMessageId },
          opId: null
        });
      }
      return clone(known.result);
    }
    const n = ++this.counter;
    const result = {
      runId: `run-${n}`,
      messageId: `msg-user-${n}`,
      sessionRev: state.session.sessionRev + 1
    };
    state.session.sessionRev = result.sessionRev;
    this.dedupe.set(key, { digest, result });
    this.stats.turns += 1;
    const run = {
      runId: result.runId,
      status: "running",
      rev: 1,
      phase: "写作",
      planRev: 1,
      model: "host/author-default",
      startedAt: this.now(),
      updatedAt: this.now(),
      stepCount: 1
    };
    const userMessage = {
      messageId: result.messageId,
      clientMessageId: input.clientMessageId,
      role: "user",
      text: input.text,
      seq: 0,
      createdAt: this.now(),
      status: "accepted",
      opId: null,
      cards: []
    };
    const assistantCards = [
      {
        kind: "summary",
        cardId: `sum-${n}`,
        opId: `op-turn-${n}`,
        title: this.world.turn.summaryTitle,
        metrics: clone(this.world.turn.summaryMetrics),
        target: this.world.turn.canvas ? clone(this.world.turn.canvas.target) : null
      }
    ];
    if (this.world.turn.approval) {
      assistantCards.push({
        kind: "approval",
        cardId: `appr-${n}`,
        opId: this.world.turn.approval.opId,
        approvalId: this.world.turn.approval.approvalId,
        operation: this.world.turn.approval.operation,
        scope: this.world.turn.approval.scope,
        destination: this.world.turn.approval.destination,
        budget: this.world.turn.approval.budget,
        risk: this.world.turn.approval.risk,
        policyRev: this.world.turn.approval.policyRev,
        expiresAt: this.world.turn.approval.expiresAt,
        status: this.world.turn.approval.status,
        decision: this.world.turn.approval.decision
      });
      state.approvals[this.world.turn.approval.approvalId] = clone(this.world.turn.approval);
    }
    const assistantMessage = {
      messageId: `msg-assistant-${n}`,
      clientMessageId: null,
      role: "assistant",
      text: this.world.turn.assistantText,
      seq: 0,
      createdAt: this.now(),
      status: "completed",
      opId: `op-turn-${n}`,
      cards: assistantCards
    };
    const deliver = () => {
      state.messages.push(clone(userMessage));
      this.emit(sessionId, {
        type: "message.accepted",
        runId: result.runId,
        opId: null,
        payload: { message: clone(userMessage) }
      });
      this.emit(sessionId, {
        type: "run.state",
        runId: result.runId,
        opId: null,
        payload: { run: clone(run) }
      });
      this.emit(sessionId, {
        type: "tool.intent",
        runId: result.runId,
        opId: `op-turn-${n}`,
        payload: {
          step: {
            stepId: `step-${n}`,
            runId: result.runId,
            toolId: "book.read",
            status: "started",
            summary: "读取当前章与设定",
            startedAt: this.now(),
            finishedAt: null
          }
        }
      });
      this.emit(sessionId, {
        type: "tool.result",
        runId: result.runId,
        opId: `op-turn-${n}`,
        payload: {
          step: {
            stepId: `step-${n}`,
            runId: result.runId,
            toolId: "book.read",
            status: "completed",
            summary: "已读取当前章与设定（已脱敏）",
            startedAt: this.now(),
            finishedAt: this.now()
          }
        }
      });
      state.messages.push(clone(assistantMessage));
      this.emit(sessionId, {
        type: "message.completed",
        runId: result.runId,
        opId: assistantMessage.opId,
        payload: { message: clone(assistantMessage) }
      });
      if (this.world.turn.canvas) {
        state.resources[canvasKey(this.world.turn.canvas.target)] = clone(
          this.world.turn.canvas.resource
        );
        this.emit(sessionId, {
          type: "canvas.open",
          runId: result.runId,
          opId: assistantMessage.opId,
          payload: {
            target: clone(this.world.turn.canvas.target),
            mode: "auto",
            resource: clone(this.world.turn.canvas.resource)
          }
        });
      }
      const completed = {
        ...run,
        status: "completed",
        rev: 2,
        updatedAt: this.now()
      };
      state.run = clone(completed);
      this.emit(sessionId, {
        type: "run.state",
        runId: result.runId,
        opId: null,
        payload: { run: clone(completed) }
      });
      this.emit(sessionId, {
        type: "usage.settled",
        runId: result.runId,
        opId: null,
        payload: { runId: result.runId, ...clone(this.world.turn.usage) }
      });
    };
    if (this.hold) {
      await new Promise((resolve) => {
        this.heldResolvers.push(() => {
          resolve();
          this.later(deliver);
        });
      });
    } else {
      this.later(deliver);
    }
    return clone(result);
  }
  async controlRun(runId, input) {
    for (const state of this.states.values()) {
      if (state.run && state.run.runId === runId) {
        if (state.run.rev !== input.expectedRev) {
          throw new WorkbenchApiError({
            code: "revision_conflict",
            message: "运行版本已变化，请刷新后再操作",
            retryable: false,
            details: { expectedRev: input.expectedRev, actualRev: state.run.rev },
            opId: input.opId
          });
        }
        const status = input.action === "pause" ? "paused" : input.action === "resume" ? "running" : input.action === "cancel" ? "cancelled" : state.run.status;
        state.run = { ...state.run, status, rev: state.run.rev + 1, updatedAt: this.now() };
        this.emit(state.session.sessionId, {
          type: "run.state",
          runId,
          opId: input.opId,
          payload: { run: clone(state.run) }
        });
        return {
          runId,
          rev: state.run.rev,
          status,
          amendedSteps: input.action === "amend" ? [`step-${this.counter}`] : []
        };
      }
    }
    throw new WorkbenchApiError({
      code: "not_found",
      message: "运行不存在",
      retryable: false,
      details: { runId },
      opId: input.opId
    });
  }
  decideWithToken(approvalId, input, token) {
    if (token !== this.authorToken) {
      throw new WorkbenchApiError({
        code: "forbidden",
        message: "审批决定必须来自受信作者通道",
        retryable: false,
        details: { approvalId, channel: "author" },
        opId: null
      });
    }
    for (const state of this.states.values()) {
      const approval = state.approvals[approvalId];
      if (!approval) continue;
      if (approval.status !== "pending") {
        throw new WorkbenchApiError({
          code: "stale_approval",
          message: "审批已处理",
          retryable: false,
          details: { approvalId, status: approval.status },
          opId: null
        });
      }
      if (approval.policyRev !== input.expectedPolicyRev) {
        throw new WorkbenchApiError({
          code: "stale_approval",
          message: "策略版本已变化，请刷新审批卡",
          retryable: false,
          details: { approvalId, expectedPolicyRev: input.expectedPolicyRev, actual: approval.policyRev },
          opId: null
        });
      }
      const receipt = {
        approvalId,
        decision: input.decision,
        scopeChoice: input.scopeChoice,
        policyRev: approval.policyRev + 1,
        receiptId: `receipt-${this.counter++}`,
        decidedAt: this.now()
      };
      approval.status = "resolved";
      approval.decision = input.decision;
      this.stats.approvalDecisions += 1;
      this.emit(state.session.sessionId, {
        type: "approval.resolved",
        runId: state.run?.runId ?? null,
        opId: approval.opId,
        payload: { approvalId, decision: input.decision, receipt: clone(receipt) }
      });
      return clone(receipt);
    }
    throw new WorkbenchApiError({
      code: "not_found",
      message: "审批不存在",
      retryable: false,
      details: { approvalId },
      opId: null
    });
  }
  async decideApproval(approvalId, input) {
    return this.decideWithToken(approvalId, input, this.authorToken);
  }
  /** 模拟模型路径：模型没有作者通道令牌，任何决定都必须被拒绝。 */
  async attemptModelDecision(approvalId, decision = "approve_once") {
    this.stats.modelDecisionAttempts += 1;
    this.decideWithToken(
      approvalId,
      { decision, scopeChoice: "once", expectedPolicyRev: 0 },
      "model:no-author-channel"
    );
    throw new Error("unreachable");
  }
  subscribeEvents(sessionId, cursor, onEvent, onError) {
    const state = this.states.get(sessionId);
    if (!state) {
      onError?.(
        new WorkbenchApiError({
          code: "not_found",
          message: "会话不存在",
          retryable: false,
          details: { sessionId },
          opId: null
        })
      );
      return () => void 0;
    }
    const set = this.listeners.get(sessionId) ?? /* @__PURE__ */ new Set();
    this.listeners.set(sessionId, set);
    set.add(onEvent);
    const pending = state.events.filter((event) => event.kind === "persisted" && event.seq > cursor);
    if (pending.length > 0) {
      queueMicrotask(() => {
        for (const event of pending) onEvent(clone(event));
      });
    }
    return () => {
      set.delete(onEvent);
    };
  }
  async getCapabilities() {
    return clone(this.world.capabilities);
  }
  async getCosts(query) {
    const report = clone(this.world.costs);
    return { ...report, groupBy: query.groupBy };
  }
  async upsertPrice(providerId, input) {
    const provider = this.world.capabilities.pricing.providers.find((item) => item.providerId === providerId);
    if (!provider) {
      throw new WorkbenchApiError({
        code: "not_found",
        message: "供应商不存在",
        retryable: false,
        details: { providerId },
        opId: input.opId
      });
    }
    const model = provider.models.find((item) => item.modelId === input.modelId);
    if (!model) {
      throw new WorkbenchApiError({
        code: "invalid_request",
        message: "模型不属于该供应商",
        retryable: false,
        details: { providerId, modelId: input.modelId },
        opId: input.opId
      });
    }
    const decimal = /^(0|[1-9][0-9]*)(\.[0-9]{1,12})?$/;
    if (!decimal.test(input.input) || !decimal.test(input.output)) {
      throw new WorkbenchApiError({
        code: "invalid_request",
        message: "单价必须是十进制字符串",
        retryable: false,
        details: { input: input.input, output: input.output },
        opId: input.opId
      });
    }
    const key = `${providerId}:${input.modelId}`;
    const current = this.modelPriceRevs.get(key) ?? 0;
    if (input.expectedRev !== current) {
      throw new WorkbenchApiError({
        code: "revision_conflict",
        message: "价目版本已变化，请刷新后再保存",
        retryable: false,
        details: { expectedRev: input.expectedRev, currentRev: current },
        opId: input.opId
      });
    }
    this.priceRev += 1;
    const rev = current + 1;
    this.modelPriceRevs.set(key, rev);
    this.stats.priceSaves += 1;
    model.hasPriceHistory = true;
    model.priceRev = rev;
    const receipt = this.world.priceReceipt;
    return {
      priceId: `price-${providerId}-${input.modelId}-${this.priceRev}`,
      providerId,
      modelId: input.modelId,
      rev,
      saved: receipt.saved,
      backfilled: receipt.backfilled,
      missing: receipt.missing,
      failures: clone(receipt.failures),
      message: `已保存 ${receipt.saved} 条；补算 ${receipt.backfilled} 条；仍缺 ${receipt.missing} 条`
    };
  }
  async listGrants(bookId) {
    const grants = this.world.grants.filter(
      (grant) => !bookId || !grant.scope.bookId || grant.scope.bookId === bookId
    );
    return clone(grants);
  }
  async revokeGrant(grantId, input) {
    const grant = this.world.grants.find((item) => item.grantId === grantId);
    if (!grant) {
      throw new WorkbenchApiError({
        code: "not_found",
        message: "授权不存在",
        retryable: false,
        details: { grantId },
        opId: input.opId
      });
    }
    if (grant.policyRev !== input.expectedPolicyRev) {
      throw new WorkbenchApiError({
        code: "revision_conflict",
        message: "策略版本已变化，请刷新",
        retryable: false,
        details: { grantId, expectedPolicyRev: input.expectedPolicyRev, actual: grant.policyRev },
        opId: input.opId
      });
    }
    grant.revokedAt = this.now();
    grant.policyRev += 1;
    this.stats.grantRevokes += 1;
    return clone(grant);
  }
  async commitChapter(input) {
    this.chapterVersion += 1;
    return {
      versionId: `${input.chapterId}-v${this.chapterVersion}`,
      bodySha256: "0".repeat(64),
      pendingRebuild: ["continuity_index"]
    };
  }
  setHold(value) {
    this.hold = value;
  }
  release() {
    const resolvers = this.heldResolvers;
    this.heldResolvers = [];
    for (const resolve of resolvers) resolve();
  }
  setLatency(ms) {
    this.latencyMs = ms;
  }
};

// src/legacyLinks.ts
var KIND_BY_SEGMENT = {
  chapter: "chapter",
  chapters: "chapter",
  outline: "outline_world",
  world: "outline_world",
  costs: "cost",
  cost: "cost",
  insights: "insights",
  run: "run_receipt",
  runs: "run_receipt"
};
function parseLegacyLink(input, base = "https://legacy.invalid") {
  let baseUrl;
  try {
    baseUrl = new URL(base);
  } catch {
    return null;
  }
  const raw = input.trim();
  if (raw === "") return null;
  const hasScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(raw);
  if (hasScheme && !/^(https?|file):/i.test(raw)) return null;
  if (/^\/\//.test(raw)) return null;
  let url;
  try {
    url = new URL(raw, baseUrl);
  } catch {
    return null;
  }
  if (url.username || url.password) return null;
  if (url.protocol === "file:") {
    if (baseUrl.protocol !== "file:") return null;
  } else if (url.protocol !== "http:" && url.protocol !== "https:") {
    return null;
  } else if (url.origin !== baseUrl.origin) {
    return null;
  }
  const params = url.searchParams;
  const bookId = params.get("book") ?? params.get("bookId") ?? null;
  const hashPath = url.hash.replace(/^#\/?/, "");
  const segments = hashPath.split("/").filter(Boolean);
  let kind = null;
  let resourceId = null;
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index];
    if (!segment) continue;
    const mapped = KIND_BY_SEGMENT[segment];
    if (mapped) {
      kind = mapped;
      resourceId = segments[index + 1] ?? null;
      break;
    }
  }
  if (!resourceId) resourceId = params.get("chapter") ?? params.get("chapterId") ?? null;
  if (!kind && params.has("costs")) kind = "cost";
  if (!bookId && !kind && !resourceId) return null;
  return { bookId, resourceId, kind, raw: url };
}
function targetFromLegacy(link, bookId) {
  if (!link.kind || !link.resourceId) return null;
  return {
    kind: link.kind,
    bookId,
    resourceId: link.resourceId,
    versionId: null,
    sourceMessageId: null
  };
}
function legacyLinkNotice(link) {
  if (!link.kind) return "旧链接已解析到当前作品，请从会话继续。";
  return "旧链接已映射到工作台画布；权限与模型设置需在设置入口重新确认。";
}

// src/index.tsx
var import_jsx_runtime19 = __toESM(require_jsx_runtime(), 1);
var WORKBENCH_VERSION = "0.1.0";
var MOUNTED = /* @__PURE__ */ new WeakMap();
function mountWorkbench(el, transport, options = {}) {
  const existing = MOUNTED.get(el);
  if (existing) return existing;
  const store = new WorkbenchStore(transport, options);
  const root = (0, import_client.createRoot)(el);
  root.render(/* @__PURE__ */ (0, import_jsx_runtime19.jsx)(App, { store }));
  el.setAttribute("data-workbench", "mounted");
  el.setAttribute("data-author-channel", options.authorChannelName ?? "author");
  const palette = options.palette ?? "aurora";
  const theme = options.theme ?? (palette === "frost" ? "light" : "dark");
  el.setAttribute("data-wb-palette", palette);
  el.setAttribute("data-wb-theme", theme);
  let unmounted = false;
  const handle = {
    store,
    transport,
    unmount() {
      if (unmounted) return;
      unmounted = true;
      root.unmount();
      store.destroy();
      el.removeAttribute("data-workbench");
      el.removeAttribute("data-author-channel");
      el.removeAttribute("data-wb-theme");
      el.removeAttribute("data-wb-palette");
      MOUNTED.delete(el);
    }
  };
  MOUNTED.set(el, handle);
  return handle;
}
export {
  EMPTY_CAPABILITIES,
  FakeTransport,
  HttpTransport,
  WORKBENCH_VERSION,
  WorkbenchApiError,
  WorkbenchStore,
  canvasKey,
  decodeEventFrame,
  extractSseFrames,
  initialState,
  layoutModeFor,
  legacyLinkNotice,
  mountWorkbench,
  parseLegacyLink,
  reducer,
  targetFromLegacy
};
