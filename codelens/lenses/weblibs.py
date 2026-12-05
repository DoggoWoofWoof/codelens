"""What the usual React libraries mean, as small building blocks: routers, data fetching, stores, forms, dialogs, icons.

To teach CodeLens another library, add its names here. Anything unknown is drawn as a labelled frame.
"""
from __future__ import annotations

import re

from .. import ir
from ..evaluator import MISSING, Cls, Env, Ext, Fn, Native, Obj, Sym
from .browser import CLIENT, VERBS
from .dom import SVG, N, css_text
from .react import Elem, React

ICONS = re.compile(r"^(lucide-react|react-icons(/|$)|@heroicons/|@mui/icons-material|@radix-ui/react-icons|@tabler/icons|@phosphor-icons/|phosphor-react|react-feather|@ant-design/icons|@fortawesome/react|@chakra-ui/icons|lucide-react-native|@expo/vector-icons|react-native-vector-icons|iconsax-react|@iconify)")
NOTHING = re.compile(r"(^|\.)(Toaster|ToastContainer|Head|Script|Helmet|Analytics|SpeedInsights|ReactQueryDevtools|ScrollRestoration|StatusBar|CssBaseline|Meta|Scripts|LiveReload|GlobalStyles|Preload|NextTopLoader|Notifications)$")
WRAPPER = re.compile(r"(Provider|Boundary|Fragment|StrictMode|Suspense|Profiler|PersistGate|AnimatePresence|LazyMotion|MotionConfig|LayoutGroup|Router|SWRConfig|ClickAwayListener|SignedIn|Portal|Presence|NoSsr|RemoveScroll|FocusScope|FocusTrap|FocusLock|GestureHandlerRootView|ClerkLoaded|Hydrate|HydrationBoundary|DndContext|SortableContext|DragDropContext|KBarPortal|ReactLenis|Theme)$")

# A few hand-drawn strokes; everything else gets a plain dot in a square.
PATHS = {"search": "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4", "close|^x$|cross|times|xmark|clear|cancel|xicon": "M6 6l12 12M18 6L6 18", "plus|add": "M12 5v14M5 12h14", "minus|remove": "M5 12h14", "check|done|tick": "M5 12l5 5L20 7",
         "chevron.*down|arrow.*drop.*down|expandmore|caret.*down|keyboardarrowdown|angledown": "M6 9l6 6 6-6", "chevron.*up|expandless|caret.*up|angleup": "M6 15l6-6 6 6", "chevron.*left|angleleft|navigatebefore": "M15 6l-6 6 6 6", "chevron.*right|caret.*right|angleright|navigatenext": "M9 6l6 6-6 6",
         "arrow.*left|back": "M20 12H4M10 6l-6 6 6 6", "arrow.*up.*right|external|openin|launch": "M7 17L17 7M8 7h9v9", "arrow.*down|download": "M12 4v14M6 12l6 6 6-6", "arrow.*up|upload": "M12 20V6M6 12l6-6 6 6", "arrow|forward|send|login|logout|exit": "M4 12h16M14 6l6 6-6 6", "menu|bars|hamburger|list": "M4 6h16M4 12h16M4 18h16",
         "trash|delete|bin": "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13", "pen|edit|pencil|write": "M4 20l1-5L16 4l4 4L9 19z", "user|person|account|people|profile": "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c0-5 4-7 8-7s8 2 8 7", "home|house": "M4 11l8-7 8 7v9H4z", "mail|envelope|email|inbox": "M3 6h18v12H3zM3 7l9 7 9-7",
         "calendar|date|event": "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4", "clock|time|history|schedule": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2", "heart|favorite|like": "M12 20C4 14 3 10 5 7c2-3 6-2 7 1 1-3 5-4 7-1 2 3 1 7-7 13z", "star|rating|sparkle": "M12 3l3 6 6 1-4.500 4.500 1 6.500-5.500-3-5.500 3 1-6.500L3 10l6-1z",
         "setting|cog|gear|slider|filter": "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4", "loader|spinner|refresh|sync|rotate|reload": "M20 12a8 8 0 1 1-3-6.200M20 4v4h-4", "eye|view|visib": "M2 12c4-7 16-7 20 0-4 7-16 7-20 0zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", "lock|shield|key|secur": "M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3",
         "chart|graph|trend|analytic|activity|insight": "M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6", "file|doc|paper|note|article": "M6 3h8l4 4v14H6zM14 3v4h4", "folder": "M3 6h6l2 3h10v10H3z", "moon|dark": "M20 14A8 8 0 1 1 10 4a7 7 0 0 0 10 10z", "sun|light|bright": "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2",
         "phone|call": "M6 3h4l2 5-3 2a12 12 0 0 0 5 5l2-3 5 2v4C12 21 3 12 6 3z", "map|location|pin|marker|place": "M12 21c5-6 7-8 7-11a7 7 0 1 0-14 0c0 3 2 5 7 11zM12 8a2 2 0 1 0 0 4 2 2 0 0 0 0-4z", "bell|notif|alert|warn|info|help|question|error": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8v5M12 16v.500",
         "dots|more|ellipsis": "M5 12h.500M12 12h.500M19 12h.500", "copy|clipboard|duplicate": "M8 8h12v12H8zM4 16V4h12", "github|code|terminal|dev": "M8 7l-5 5 5 5M16 7l5 5-5 5", "play": "M7 4l13 8-13 8z", "pause|stop": "M8 5v14M16 5v14", "cart|bag|shop|store": "M4 5h3l2 10h9l2-7H8M10 20h.500M17 20h.500", "chat|message|comment|bot": "M4 5h16v11H10l-5 4v-4H4z",
         "image|photo|picture|camera": "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4", "link|chain": "M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1", "save|bookmark": "M6 4h12v17l-6-4-6 4z", "grid|dashboard|layout|apps": "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"}

# Component name -> (host element, style). Covers MUI, Ant Design, Chakra, Mantine, React Bootstrap, NextUI... by the words they share.
PLAIN = {
    "Box": ("div", {}), "Container": ("div", {"maxWidth": 1140, "margin": "0 auto", "padding": "0 16px"}), "Paper": ("div", {"border": "1px solid #ddd", "borderRadius": 6, "background": "#fff"}), "Card": ("div", {"border": "1px solid #ddd", "borderRadius": 8, "background": "#fff", "overflow": "hidden"}),
    "CardContent": ("div", {"padding": 16}), "CardBody": ("div", {"padding": 16}), "CardHeader": ("div", {"padding": 16, "fontWeight": 600}), "CardFooter": ("div", {"padding": 16}), "CardActions": ("div", {"padding": 8, "display": "flex", "gap": 8}), "CardMedia": ("div", {"background": "#e8e8e8", "minHeight": 120}),
    "Stack": ("div", {"display": "flex", "flexDirection": "column", "gap": 8}), "VStack": ("div", {"display": "flex", "flexDirection": "column", "gap": 8, "alignItems": "center"}), "HStack": ("div", {"display": "flex", "gap": 8, "alignItems": "center"}), "Flex": ("div", {"display": "flex"}), "Group": ("div", {"display": "flex", "gap": 12, "alignItems": "center"}), "Space": ("div", {"display": "flex", "gap": 8, "alignItems": "center"}),
    "Center": ("div", {"display": "flex", "alignItems": "center", "justifyContent": "center"}), "Grid": ("div", {"display": "flex", "flexWrap": "wrap", "gap": 16}), "SimpleGrid": ("div", {"display": "grid", "gridTemplateColumns": "repeat(auto-fit,minmax(200px,1fr))", "gap": 16}), "GridItem": ("div", {}), "Row": ("div", {"display": "flex", "flexWrap": "wrap", "gap": 16}), "Col": ("div", {"flex": "1 1 0"}), "Column": ("div", {"flex": "1 1 0"}),
    "Wrap": ("div", {"display": "flex", "flexWrap": "wrap", "gap": 8}), "Spacer": ("div", {"flex": 1}), "Divider": ("hr", {}), "Separator": ("div", {"borderTop": "1px solid #ddd"}), "AppBar": ("header", {"background": "#1c5cab", "color": "#fff"}), "Toolbar": ("div", {"display": "flex", "alignItems": "center", "gap": 8, "padding": "8px 16px", "minHeight": 48}), "Navbar": ("nav", {"display": "flex", "alignItems": "center", "gap": 16, "padding": "8px 16px"}), "Nav": ("div", {"display": "flex", "gap": 12}),
    "Typography": ("p", {}), "Text": ("p", {}), "Heading": ("h2", {}), "Title": ("h2", {}), "Paragraph": ("p", {}), "Link": ("a", {}), "Button": ("button", {"padding": "6px 14px", "borderRadius": 6, "border": "1px solid #1c5cab", "background": "#2a6fc4", "color": "#fff", "cursor": "pointer"}), "IconButton": ("button", {"padding": 6, "border": 0, "background": "none", "cursor": "pointer"}), "Fab": ("button", {"borderRadius": 99, "padding": 14, "border": 0}),
    "ButtonGroup": ("div", {"display": "flex", "gap": 4}), "Input": ("input", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6, "width": "100%"}), "Password": ("input", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6}), "PasswordInput": ("input", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6}), "OutlinedInput": ("input", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6}),
    "InputBase": ("input", {"padding": "6px 10px", "border": 0}), "NumberInput": ("input", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6}), "TextField": ("input", {"padding": "10px 12px", "border": "1px solid #bbb", "borderRadius": 6}), "TextInput": ("input", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6}), "Textarea": ("textarea", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6, "width": "100%"}), "TextareaAutosize": ("textarea", {}), "TextArea": ("textarea", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6}),
    "Checkbox": ("input", {}), "Radio": ("input", {}), "Switch": ("input", {}), "Select": ("select", {"padding": "6px 10px", "border": "1px solid #bbb", "borderRadius": 6}), "MenuItem": ("option", {}), "Option": ("option", {}), "SelectItem": ("option", {}), "Form": ("form", {"display": "grid", "gap": 12}), "FormControl": ("div", {}), "FormGroup": ("div", {}), "FormLabel": ("label", {}), "InputLabel": ("label", {}), "Label": ("label", {}), "FormControlLabel": ("label", {"display": "flex", "gap": 6, "alignItems": "center"}), "FormHelperText": ("small", {}), "FormErrorMessage": ("small", {"color": "#b3261e"}),
    "List": ("ul", {"listStyle": "none", "padding": 0}), "ListItem": ("li", {"padding": "8px 12px"}), "ListItemButton": ("div", {"padding": "8px 12px", "cursor": "pointer", "display": "flex", "gap": 8}), "ListItemText": ("div", {}), "ListItemIcon": ("span", {}), "ListGroup": ("ul", {"listStyle": "none", "padding": 0}), "Table": ("table", {"width": "100%", "borderCollapse": "collapse"}), "TableContainer": ("div", {"overflow": "auto"}), "TableHead": ("thead", {}), "Thead": ("thead", {}), "TableHeader": ("thead", {}), "TableBody": ("tbody", {}), "Tbody": ("tbody", {}), "TableRow": ("tr", {}), "Tr": ("tr", {}),
    "TableCell": ("td", {"padding": 8, "borderBottom": "1px solid #ddd"}), "Td": ("td", {"padding": 8}), "Th": ("th", {"padding": 8, "textAlign": "left"}), "TableColumn": ("th", {"padding": 8}), "Image": ("img", {}), "Img": ("img", {}), "Avatar": ("span", {"display": "inline-grid", "placeItems": "center", "width": 40, "height": 40, "borderRadius": 99, "background": "#d7d7d7", "overflow": "hidden"}),
    "Badge": ("span", {"padding": "2px 8px", "borderRadius": 99, "background": "#e4e9f2", "fontSize": 12}), "Chip": ("span", {"padding": "3px 10px", "borderRadius": 99, "background": "#e4e9f2", "fontSize": 13}), "Tag": ("span", {"padding": "2px 8px", "borderRadius": 4, "background": "#e4e9f2", "fontSize": 12}), "Alert": ("div", {"padding": 12, "borderRadius": 6, "background": "#eef3fb", "border": "1px solid #c8d7ee"}), "AlertTitle": ("strong", {}), "CircularProgress": ("span", {"display": "inline-block", "width": 24, "height": 24, "border": "3px solid #2a6fc4", "borderTopColor": "transparent", "borderRadius": 99}),
    "Spinner": ("span", {"display": "inline-block", "width": 24, "height": 24, "border": "3px solid #2a6fc4", "borderTopColor": "transparent", "borderRadius": 99}), "Spin": ("span", {"display": "inline-block", "width": 24, "height": 24, "border": "3px solid #2a6fc4", "borderTopColor": "transparent", "borderRadius": 99}), "Skeleton": ("div", {"background": "#e6e6e6", "borderRadius": 6, "minHeight": 16}), "LinearProgress": ("div", {"height": 4, "background": "#2a6fc4"}), "Progress": ("div", {"height": 8, "background": "#2a6fc4", "borderRadius": 9}),
    "Layout": ("div", {}), "Header": ("header", {"padding": 12}), "Footer": ("footer", {"padding": 12}), "Content": ("main", {"padding": 12}), "Sider": ("aside", {"width": 200}), "Body": ("div", {}), "Item": ("div", {}), "Section": ("section", {}), "Code": ("code", {}), "Kbd": ("kbd", {}), "Blockquote": ("blockquote", {}), "InputGroup": ("div", {"display": "flex", "gap": 4}), "InputLeftElement": ("span", {}), "InputRightElement": ("span", {}), "InputAdornment": ("span", {}), "Breadcrumb": ("nav", {"display": "flex", "gap": 6}), "Breadcrumbs": ("nav", {"display": "flex", "gap": 6}),
}
UI = re.compile(r"^(@mui/|@material-ui/|antd|@chakra-ui/|@mantine/|react-bootstrap|reactstrap|@nextui-org/|@heroui/|flowbite-react|@fluentui/|semantic-ui-react|evergreen-ui|primereact|@geist-ui|@shadcn|rsuite|@blueprintjs|grommet|@headlessui/tailwind|@tremor|daisyui|react-daisyui|@radix-ui/themes|native-base|react-native-paper)")
SPACE = {"m": ["margin"], "p": ["padding"], "mt": ["marginTop"], "mb": ["marginBottom"], "ml": ["marginLeft"], "mr": ["marginRight"], "pt": ["paddingTop"], "pb": ["paddingBottom"], "pl": ["paddingLeft"], "pr": ["paddingRight"], "mx": ["marginLeft", "marginRight"], "my": ["marginTop", "marginBottom"], "px": ["paddingLeft", "paddingRight"], "py": ["paddingTop", "paddingBottom"],
         "gap": ["gap"], "spacing": ["gap"], "rowGap": ["rowGap"], "columnGap": ["columnGap"]}
STYLED = {"bg": "background", "bgcolor": "background", "backgroundColor": "background", "w": "width", "h": "height", "minH": "minHeight", "maxW": "maxWidth", "minW": "minWidth", "maxH": "maxHeight", "direction": "flexDirection", "flexDir": "flexDirection", "align": "alignItems", "justify": "justifyContent", "rounded": "borderRadius", "templateColumns": "gridTemplateColumns", "shadow": "boxShadow",
          **{k: k for k in ("width", "height", "minWidth", "maxWidth", "minHeight", "maxHeight", "display", "flexDirection", "alignItems", "justifyContent", "textAlign", "fontWeight", "fontSize", "color", "border", "borderRadius", "position", "top", "left", "right", "bottom", "overflow", "flex", "flexWrap", "flexGrow", "zIndex", "opacity", "lineHeight", "letterSpacing", "textTransform", "cursor", "background", "boxShadow", "borderBottom", "borderTop", "gridTemplateColumns")}}

# Radix, Headless UI and friends: parts that share an "open" or a "value".
GROUPS = re.compile(r"^(@radix-ui/react-([\w-]+)|radix-ui|@headlessui/react|vaul|cmdk|@base-ui-components/react(/[\w-]+)?|react-aria-components)(?:\.|$)")
FLOATING = re.compile(r"popover|dropdown|select|tooltip|hover|menubar|context|menu|listbox|combobox|navigation", re.I)

NATIVE = {"View": ("div", {}), "SafeAreaView": ("div", {"flex": 1}), "ScrollView": ("div", {"overflow": "auto"}), "KeyboardAvoidingView": ("div", {}), "Text": ("div", {"whiteSpace": "pre-wrap"}), "TouchableOpacity": ("div", {"cursor": "pointer"}), "TouchableHighlight": ("div", {"cursor": "pointer"}), "TouchableWithoutFeedback": ("div", {"cursor": "pointer"}), "Pressable": ("div", {"cursor": "pointer"}),
          "Button": ("button", {"padding": "8px 14px"}), "TextInput": ("input", {}), "Image": ("img", {}), "ImageBackground": ("div", {"background": "#ddd"}), "Modal": ("div", {"position": "fixed", "inset": 0, "background": "#fff"}), "Switch": ("input", {}), "ActivityIndicator": ("span", {"display": "inline-block", "width": 22, "height": 22, "border": "3px solid #888", "borderTopColor": "transparent", "borderRadius": 99}),
          "LinearGradient": ("div", {}), "BlurView": ("div", {}), "Animated.View": ("div", {}), "Animated.Text": ("div", {}), "Animated.ScrollView": ("div", {"overflow": "auto"}), "Animated.Image": ("img", {})}
NATIVE_PKG = re.compile(r"^(react-native|expo-linear-gradient|expo-image|expo-blur|react-native-safe-area-context|react-native-gesture-handler|react-native-reanimated|react-native-web)(\.|$)")


class Libraries(React):
    def __init__(self, project):
        super().__init__(project)
        self.styles: dict = {}                   # class name -> css, from styled-components
        self.stores: list = []
        self.redirects = 0
        self.matched: list = []                  # route elements that match the address, outermost first
        self.toasts: list = []
        self.theme = {"theme": "light"}

    # ================================================================ functions

    def lib_call(self, name, args, kw, node, env):
        a = args[0] if args else None
        b = args[1] if len(args) > 1 else None
        pkg, leaf = self.split(name)
        fn = getattr(self, "x_" + leaf, None) if leaf.isidentifier() else None
        if fn is not None and pkg and not (pkg.startswith("@") and "icons" in pkg):
            r = fn(pkg, args, node, env)
            if r is not MISSING:
                return r
        if pkg in ("axios", "ky", "got", "superagent") or name in ("axios", "ky", "got"):
            return self.client(leaf if pkg else "", "", args, node, env)
        if pkg in ("clsx", "classnames", "classcat", "cx") or name in ("clsx", "classnames", "cn", "classcat", "cx") or leaf in ("clsx", "cx") and pkg != "":
            return self.join_classes(args)
        if leaf in ("twMerge", "twJoin"):
            s = self.join_classes(args)
            return self.tailwind().merge(s) if leaf == "twMerge" and isinstance(s, str) else s
        if leaf == "cva" or leaf == "tv":
            return self.variants(a, b, leaf)
        if re.search(r"toast|sonner|notistack|message$|notification", pkg + "." + name, re.I) and leaf in ("toast", "success", "error", "info", "warning", "warn", "loading", "message", "open", "default", "enqueueSnackbar", "promise", "show") or name in ("toast", "react-hot-toast", "react-toastify"):
            self.toast(a, leaf, node, env)
            return None
        if pkg.startswith(("styled-components", "@emotion/", "styled-jsx", "@mui/", "@linaria", "@stitches")):
            r = self.styled_call(pkg, leaf, args, node, env)
            if r is not MISSING:
                return r
        if pkg.startswith("next/font"):
            return {"className": "", "variable": "", "style": {}}
        if name == "next/dynamic" or name in ("@loadable/component", "react-loadable"):
            return Obj("", {"load": a}, "lazy")
        if pkg in ("next/navigation", "react-router-dom", "react-router", "expo-router") and leaf in ("redirect", "permanentRedirect"):
            self.redirect(self.text(a), node, env)
            return None
        if leaf == "notFound" and pkg == "next/navigation":
            self.note("goto", "shows the 404 page", node, env)
            return None
        if leaf in ("createBrowserRouter", "createHashRouter", "createMemoryRouter"):
            return Obj("", {"routes": a}, "router")
        if leaf == "createRoutesFromElements":
            return a
        if name in ("moment", "dayjs") or pkg == "luxon":
            return self.date(args)
        if pkg.startswith("date-fns"):
            return self.date_fns(leaf, args)
        if pkg.startswith("lodash") or pkg in ("underscore", "use-debounce") or name.startswith("lodash"):
            if leaf in ("debounce", "throttle", "memoize", "once", "useDebouncedCallback", "cloneDeep", "identity") or name in ("lodash/debounce", "lodash.debounce", "lodash/throttle", "lodash.throttle"):
                return a
            if leaf in ("useDebounce",):
                return [a, None]
        if leaf == "createClient" and "supabase" in pkg:
            return Sym("supabase")
        if leaf in ("StyleSheet.create", "StyleSheet.flatten"):
            return a
        if name.endswith("StyleSheet.create"):
            return a
        if pkg.startswith("react-native"):
            if leaf in ("useWindowDimensions",) or name.endswith("Dimensions.get"):
                return {"width": 390, "height": 780}
            if name.endswith("Platform.select"):
                return (a.get("web") or a.get("default") or a.get("ios")) if isinstance(a, dict) else a
            if name.endswith("Alert.alert"):
                self.note("alert", self.text(a) + (": " + self.text(b) if b else ""), node, env)
                return None
            if leaf == "useSafeAreaInsets":
                return {"top": 0, "bottom": 0, "left": 0, "right": 0}
        if leaf.startswith("use") and self.mode == "render" and re.search(r"use(Auth|User|Session|Clerk|CurrentUser)\w*$", leaf):
            return {"data": Sym("session"), "status": "authenticated", "user": Sym("user"), "isLoaded": True, "isSignedIn": True, "isAuthenticated": True, "isLoading": False, "loading": False, "session": Sym("session"), "signOut": Sym("signOut"), "userId": Sym("userId"), "logout": Sym("logout"), "loginWithRedirect": Sym("login")}
        return MISSING

    @staticmethod
    def split(name):
        """"@scope/pkg/sub.a.b" -> ("@scope/pkg/sub", "b")"""
        i = name.find(".", name.rfind("/") + 1)
        return (name[:i], name.split(".")[-1]) if i > 0 else ("", name)

    def tailwind(self):
        from .tailwind import Tailwind
        return self.p.once("tailwind:plain", Tailwind)

    # ------------------------------------------------------------------- classes

    def join_classes(self, args) -> str:
        out = []

        def add(x):
            if isinstance(x, (list, tuple)):
                for y in x:
                    add(y)
            elif isinstance(x, dict):
                out.extend(str(k) for k, v in x.items() if k != "…" and self.truthy(v))
            elif isinstance(x, Sym):
                out.append(self.class_text(x) if x.tag == "text" else "")
            elif isinstance(x, (str, int)) and not isinstance(x, bool) and x:
                out.append(str(x))
        add(args)
        return " ".join(x for x in out if x)

    def variants(self, base, conf, leaf):
        if leaf == "tv" and isinstance(base, dict):
            base, conf = base.get("base"), base
        conf = conf if isinstance(conf, dict) else {}

        def pick(args, kw):
            p = args[0] if args and isinstance(args[0], dict) else {}
            chosen = {k: p.get(k) if p.get(k) is not None and not isinstance(p.get(k), Sym) else d for k, d in {**{k: None for k in conf.get("variants") or {}}, **(conf.get("defaultVariants") or {})}.items()}
            out = [base]
            for k, options in (conf.get("variants") or {}).items():
                v = chosen.get(k)
                out.append(options.get(v if isinstance(v, str) else "true" if v is True else "false" if v is False else v) if isinstance(options, dict) and not isinstance(v, (list, dict)) else None)
            for c in conf.get("compoundVariants") or []:
                if isinstance(c, dict) and all(chosen.get(k) == v or isinstance(v, list) and chosen.get(k) in v for k, v in c.items() if k not in ("class", "className")):
                    out.append(c.get("class") or c.get("className"))
            return self.join_classes([*out, p.get("className"), p.get("class")])
        return Native(pick, "variants")

    def toast(self, a, leaf, node, env):
        t = a
        if isinstance(a, dict):
            t = " – ".join(self.text(a[k]) for k in ("title", "message", "description") if a.get(k) is not None) or "message"
        s = self.text(t)
        self.toasts.append({"text": s[:200], "kind": leaf if leaf in ("success", "error", "warning", "info") else "info"})
        self.note("toast", s[:200], node, env)

    # ------------------------------------------------------------------ requests

    def client(self, leaf, base, args, node, env):
        a = args[0] if args else None
        if leaf == "create" or leaf == "extend":
            return Obj("", {"base": a.get("baseURL") or a.get("prefixUrl") or "" if isinstance(a, dict) else ""}, "http")
        if leaf == "isAxiosError" or leaf == "isCancel":
            return False
        if leaf in ("all", "spread"):
            return a
        if isinstance(a, dict):
            url, verb = a.get("url", ""), a.get("method") if isinstance(a.get("method"), str) else "GET"
        else:
            url, verb = a, leaf if leaf in VERBS and leaf != "request" else "GET"
            if leaf in ("", "axios", "ky", "got") and len(args) > 1 and isinstance(args[1], dict) and isinstance(args[1].get("method"), str):
                verb = args[1]["method"]
        b, u = self.text(base), self.text(url)
        return self.request(verb.upper(), u if not b or re.match(r"https?:", u) else b.rstrip("/") + "/" + u.lstrip("/"), node, env)

    def query(self, fn, name, node, env, deps=None, args=()):
        """useQuery / useSWR: ask once, then keep the answer."""
        h = self.hook("query", node)
        if h["new"] or self.changed(h.get("deps"), [self.text(x) for x in deps or []]):
            h["deps"] = [self.text(x) for x in deps or []]
            h["name"], v = "", None
            if isinstance(fn, (Fn, Native)):
                v = self.call(fn, list(args), {}, node, env)
            h["value"] = Sym(v.label, "data") if isinstance(v, Sym) and v.tag == "resp" else v if v is not None else Sym(name or "data", "data")
        data = h["value"]
        busy = Sym("isLoading", "bool", False)
        again = Native(lambda a, k: self.note("request", f"asks again for {name or 'the data'}", *self.here, route=None))
        return {"data": data, "error": None, "isLoading": busy, "isPending": busy, "isFetching": False, "isError": False, "isSuccess": True, "status": "success", "refetch": again, "mutate": again, "isValidating": False, "loading": busy,
                "hasNextPage": False, "fetchNextPage": again, "isFetchingNextPage": False, "isRefetching": False, "fetchStatus": "idle"}

    def x_useQuery(self, pkg, args, node, env):
        a = args[0] if args else None
        o = a if isinstance(a, dict) else next((x for x in args[1:] if isinstance(x, dict)), {})
        key = o.get("queryKey") if isinstance(a, dict) else a
        fn = o.get("queryFn") or next((x for x in args if isinstance(x, (Fn, Native))), None)
        first = next((x for x in (key if isinstance(key, list) else [key]) if isinstance(x, str)), "")
        if "apollo" in pkg or "urql" in pkg:
            self.mode == "render" and self.note("request", "GraphQL query", node, env, route=None)
        r = self.query(fn, first.strip("/").split("/")[-1], node, env, key if isinstance(key, list) else [key], [{"queryKey": key, "signal": Sym("signal"), "pageParam": 1}])
        if isinstance(o.get("select"), (Fn, Native)):
            r["data"] = self.call(o["select"], [r["data"]], {}, node, env)
        return r if "urql" not in pkg else [r, Sym("reexecute")]

    x_useSuspenseQuery = x_useLazyQuery = x_useQuery

    def x_useInfiniteQuery(self, pkg, args, node, env):
        r = self.x_useQuery(pkg, args, node, env)
        r["data"] = {"pages": [r["data"]], "pageParams": [1]}
        return r

    def x_useSWR(self, pkg, args, node, env):
        key, fn = (args + [None, None])[:2]
        k = self.call(key, [], {}, node, env) if isinstance(key, Fn) else key
        return self.query(fn, self.text(k).strip("/").split("/")[-1] if k is not None else "", node, env, [k], k if isinstance(k, list) else [k])

    def x_useMutation(self, pkg, args, node, env):
        o = next((x for x in args if isinstance(x, dict)), {})
        fn = o.get("mutationFn") or next((x for x in args if isinstance(x, (Fn, Native))), None)

        def run(a, k):
            n, e = self.here
            v = self.call(fn, list(a[:1]), {}, n, e) if fn is not None else Sym("result", "data")
            for opts in (o, a[1] if len(a) > 1 and isinstance(a[1], dict) else {}):
                for when in ("onSuccess", "onCompleted", "onSettled"):
                    if isinstance(opts.get(when), (Fn, Native)):
                        self.call(opts[when], [v, a[0] if a else None] if when != "onSettled" else [v, None, a[0] if a else None], {}, n, e)
            return v
        go = Native(run, "mutate")
        r = {"mutate": go, "mutateAsync": go, "isPending": False, "isLoading": False, "isError": False, "isSuccess": False, "error": None, "data": None, "reset": Native(lambda a, k: None), "status": "idle", "trigger": go, "isMutating": False, "loading": False}
        return [go, r] if "apollo" in pkg else r

    def x_useSWRMutation(self, pkg, args, node, env):
        key, fn = (args + [None, None])[:2]
        return self.x_useMutation(pkg, [{"mutationFn": Native(lambda a, k: self.call(fn, [key, {"arg": a[0] if a else None}], {}, *self.here))}], node, env)

    def x_useQueryClient(self, pkg, args, node, env):
        return Obj("", {"*quiet": "queryClient"}, "quiet")

    x_QueryClient = x_useApolloClient = x_useSWRConfig = x_useQueryClient

    # ------------------------------------------------------------------- routers

    def go(self, url):
        url = self.text(url) if not isinstance(url, dict) else self.text(url.get("pathname", "/"))
        url = re.sub(r"^https?://localhost(:\d+)?", "", re.sub(r"\{[^{}]*\}", "1", url))
        if re.match(r"[a-z]+:|//", url):
            self.note("goto", f"leaves the app for {url[:80]}")
            return
        here = self.url.split("?")[0]
        if url.startswith(("?", "#")):
            url = here + (url if url[0] == "?" else "")
        elif not url.startswith("/"):
            import posixpath
            url = posixpath.normpath(posixpath.join(here if url.startswith("..") or here == "/" else here + "/", url)) if url else here
        url = url.split("#")[0] or "/"
        if url != self.url:
            self.url = url
            self.dirty = True

    def redirect(self, to, node=None, env=None):
        if self.redirects < 6:
            self.redirects += 1
            self.note("goto", f"redirected to {to}", node, env)
            self.go(to)

    def router(self):
        def to(a, k):
            x = a[0] if a else None
            if isinstance(x, int):
                self.note("goto", "back" if x < 0 else "forward", *self.here)
            elif x is not None:
                self.note("goto", self.text(x.get("pathname", "")) if isinstance(x, dict) else self.text(x), *self.here)
                self.go(x)
        path, _, q = self.url.partition("?")
        quiet = Native(lambda a, k: None)
        return {"push": Native(to, "push"), "replace": Native(to, "replace"), "navigate": Native(to, "navigate"), "back": Native(lambda a, k: to([-1], k), "back"), "goBack": Native(lambda a, k: to([-1], k), "goBack"), "refresh": quiet, "prefetch": quiet, "pathname": path, "asPath": self.url, "listen": quiet, "dismiss": quiet,
                "query": {**self.params(), **dict(self.web_object("URLSearchParams", [q], None, None).fields["*q"])}, "isReady": True, "events": Obj("", {"*quiet": "events"}, "quiet"), "location": self.location(), "route": path, "canGoBack": Native(lambda a, k: True), "setOptions": quiet, "addListener": Native(lambda a, k: quiet)}

    def params(self):
        return dict(self.ctx.get("*params") or {})

    def location(self):
        path, _, q = self.url.partition("?")
        return {"pathname": path, "search": "?" + q if q else "", "hash": "", "state": None, "key": "default"}

    def x_useRouter(self, pkg, args, node, env):
        h = self.hook("router", node)                            # the same object every time, or effects that depend on it never rest
        h.setdefault("value", {}).update(self.router())
        return h["value"]

    x_useHistory = x_useNavigation = x_useRouter

    def x_useNavigate(self, pkg, args, node, env):
        h = self.hook("router", node)
        return h.setdefault("value", self.router()["push"])

    def x_usePathname(self, pkg, args, node, env):
        return self.url.split("?")[0]

    def x_useLocation(self, pkg, args, node, env):
        return [self.url.split("?")[0], self.router()["push"]] if pkg == "wouter" else self.location()

    def x_useParams(self, pkg, args, node, env):
        return self.params()

    x_useLocalSearchParams = x_useGlobalSearchParams = x_useParams

    def x_useRoute(self, pkg, args, node, env):
        return {"params": self.ctx.get("*screen") or self.params(), "name": ""} if "wouter" not in pkg else [False, {}]

    def x_useSearchParams(self, pkg, args, node, env):
        q = self.url.partition("?")[2]
        o = self.web_object("URLSearchParams", [q], node, env)
        if pkg.startswith("next"):
            return o

        def put(a, k):
            v = a[0] if a else None
            if isinstance(v, (Fn, Native)):
                v = self.call(v, [o], {}, *self.here)
            p = v if isinstance(v, Obj) else self.web_object("URLSearchParams", [v], *self.here)
            self.go(self.url.split("?")[0] + "?" + self.text(p))
        return [o, Native(put, "setSearchParams")]

    def x_useLoaderData(self, pkg, args, node, env):
        return Sym("loaderData", "data")

    def x_useOutletContext(self, pkg, args, node, env):
        return self.ctx.get("*outlet", Sym("outletContext"))

    def x_useRouteError(self, pkg, args, node, env):
        return Sym("error")

    def x_useMatch(self, pkg, args, node, env):
        m = self.fit(self.text(args[0] if args else ""), self.url.split("?")[0], False)
        return {"params": m[0], "pathname": self.url} if m else None

    def x_useRouteMatch(self, pkg, args, node, env):
        return {"path": self.ctx.get("*base", "") or "", "url": self.ctx.get("*base", "") or "", "params": self.params()} if not args else self.x_useMatch(pkg, args, node, env)

    def x_useSegments(self, pkg, args, node, env):
        return [s for s in self.url.split("?")[0].split("/") if s]

    def x_useSelectedLayoutSegment(self, pkg, args, node, env):
        return next(iter(self.x_useSegments(pkg, args, node, env)), None)

    def x_useRoutes(self, pkg, args, node, env):
        return Elem(Ext("react-router-dom.Routes"), {"*routes": args[0] if args else []}, None, node.span, env.path, "Routes")

    @staticmethod
    def fit(pattern, path, loose):
        """"/users/:id" against "/users/7" -> ({id: 7}, what is left)"""
        want, have = [s for s in pattern.split("/") if s], [s for s in path.split("/") if s]
        params = {}
        for i, s in enumerate(want):
            if s.startswith("*"):
                params["*"] = "/".join(have[i:])
                return params, []
            opt = s.endswith("?")
            if i >= len(have):
                if opt:
                    continue
                return None
            if s.startswith(":") or s.startswith("$"):
                params[re.sub(r"\(.*\)|[?:$+*]", "", s)] = have[i]
            elif s.lower() != have[i].lower():
                return None
        left = have[len(want):]
        return (params, left) if loose or not left else None

    def routes_of(self, v) -> list:
        """<Route> elements, or the objects given to createBrowserRouter, in one shape."""
        out = []
        for x in v if isinstance(v, (list, tuple)) else [v]:
            if isinstance(x, (list, tuple)) or isinstance(x, Elem) and x.type is None:
                out += self.routes_of(x if not isinstance(x, Elem) else x.props.get("children"))
            elif isinstance(x, (Elem, dict)):
                p = x.props if isinstance(x, Elem) else x
                el = p.get("element")
                if el is None and p.get("Component") is not None:
                    el = Elem(p["Component"], {}, None, getattr(x, "span", None), getattr(x, "path", ""), "Component")
                if el is None and p.get("lazy") is not None:
                    el = Elem(Obj("", {"load": p["lazy"]}, "lazy"), {}, None, getattr(x, "span", None), getattr(x, "path", ""), "lazy")
                out.append({"path": p.get("path") if isinstance(p.get("path"), str) else "", "index": bool(p.get("index")), "el": el, "kids": self.routes_of(p.get("children")) if p.get("children") is not None else [], "at": x if isinstance(x, Elem) else el})
        return out

    def choose(self, routes, left, base=""):
        best = None
        for r in routes:
            pat = r["path"]
            if pat.startswith("/") and base:
                f = self.fit(pat.rstrip("/"), base + "/" + "/".join(left), True)
                score = len([s for s in pat.split("/") if s]) * 10
            else:
                f = self.fit(pat, "/".join(left), True)
                score = sum(0 if s.startswith("*") else 3 if s.startswith(":") else 10 for s in pat.split("/") if s)
            if f is None:
                continue
            params, rest = f
            chain, extra = None, 0
            if r["kids"]:
                used = "/".join([base.strip("/"), *left[:len(left) - len(rest)]]).strip("/")
                sub = self.choose(r["kids"], rest, "/" + used if used else "")
                if sub is not None:
                    chain, extra, params = [r, *sub[1]], sub[0], {**params, **sub[2]}
            if chain is None:
                if rest or r["kids"] and r["path"] == "" and not r["index"] and left:
                    continue
                chain = [r]
                extra = 2 if r["index"] else 0
            if best is None or score + extra > best[0]:
                best = (score + extra, chain, params)
        return best

    def e_routes(self, e, up, key, ctx):
        routes = self.routes_of(e.props["*routes"] if "*routes" in e.props else e.props.get("children"))
        base = ctx.get("*base") or ""
        have = [s for s in self.url.split("?")[0].split("/") if s]
        left = have[len([s for s in base.split("/") if s]):]
        hit = self.choose(routes, left)
        if hit is None:
            up.add(N("cl-error", {"data-name": "Routes"}, [N("#", text=f"No route here matches {self.url}")], e.span, e.path)).comp = self.parent
            return
        self.follow(hit[1], {**ctx, "*params": {**(ctx.get("*params") or {}), **hit[2]}}, up, key, base)

    def follow(self, chain, ctx, up, key, base):
        r = chain[0]
        self.matched.append({"route": r["path"] or ("index" if r["index"] else ""), "path": r["at"].path if r["at"] else "", "span": r["at"].span if r["at"] else None})
        consumed = [s for s in r["path"].split("/") if s and not s.startswith("*")]
        have = [s for s in self.url.split("?")[0].split("/") if s]
        n = len([s for s in base.split("/") if s]) + len(consumed) if not r["path"].startswith("/") or not base else len(consumed)
        here = {**ctx, "*chain": chain[1:], "*base": "/" + "/".join(have[:n]) if n else ""}
        name = (r["path"] or ("index" if r["index"] else "layout")).replace(".", "_")
        if r["el"] is not None:
            self.draw(r["el"], up, f"{key}/{name}", here)
        elif chain[1:]:
            self.follow(chain[1:], ctx, up, f"{key}/{name}", here["*base"])

    def e_switch(self, e, up, key, ctx):
        for x in self.flat(e.props.get("children")):
            p = x.props
            pats = p.get("path") if isinstance(p.get("path"), list) else [p.get("path", p.get("from"))]
            for pat in pats:
                m = self.fit(pat, self.url.split("?")[0], not p.get("exact") and not (x.name == "Route" and "wouter" in getattr(x.type, "name", ""))) if isinstance(pat, str) and pat != "*" else ({}, [])
                if m is not None:
                    if x.name == "Redirect" or isinstance(x.type, Ext) and x.type.name.endswith("Redirect"):
                        self.redirect(self.text(p.get("to")), self.site(x), Env(None, x.path))
                        return
                    self.draw(x, up, f"{key}/{str(pat).replace('.', '_')}", ctx)
                    return

    def flat(self, v):
        out = []
        for x in v if isinstance(v, (list, tuple)) else [v]:
            if isinstance(x, (list, tuple)):
                out += self.flat(x)
            elif isinstance(x, Elem):
                out += self.flat(x.props.get("children")) if x.type is None else [x]
        return out

    def e_route(self, e, up, key, ctx):
        """React Router 5 (and wouter): a Route draws itself when the address fits."""
        p = e.props
        pats = p.get("path") if isinstance(p.get("path"), list) else [p.get("path")]
        for pat in pats:
            m = self.fit(pat, self.url.split("?")[0], not p.get("exact")) if isinstance(pat, str) and pat != "*" else ({}, [])
            if m is None:
                continue
            self.matched.append({"route": pat or "", "path": e.path, "span": e.span})
            params = {**(ctx.get("*params") or {}), **m[0]}
            ctx = {**ctx, "*params": params, "*base": ctx.get("*base") or ""}
            given = {"match": {"params": params, "url": self.url, "path": pat or ""}, "location": self.location(), "history": self.router(), "params": params}
            c = p.get("component")
            if c is not None:
                return self.element(Elem(c, given, None, e.span, e.path, e.name), up, key, ctx)
            fn = p.get("render") or p.get("children")
            return self.draw(self.call(fn, [given], {}, self.site(e), Env(None, e.path)) if isinstance(fn, (Fn, Native)) else fn, up, key, ctx)

    def e_link(self, e, up, key, ctx, to="href"):
        p = dict(e.props)
        url = p.pop("to", p.pop("href", ""))
        url = self.text(url.get("pathname", "")) if isinstance(url, dict) else self.text(url)
        if to == "to" and url and not url.startswith(("/", "http", "#", "?", "mailto:")):
            import posixpath
            url = posixpath.normpath(posixpath.join(ctx.get("*base") or "/", url))
        here = self.url.split("?")[0]
        active = here == url or not p.pop("end", False) and url not in ("", "/") and here.startswith(url + "/")
        state = {"isActive": active, "isPending": False, "isTransitioning": False}
        for k in ("className", "style", "children"):
            if isinstance(p.get(k), Fn):
                p[k] = self.call(p[k], [state], {}, self.site(e), Env(None, e.path))
        if active and e.name == "NavLink":
            p["className"] = f"{self.text(p.get('className'))} active".strip()
        for k in ("activeClassName", "activeStyle"):
            v = p.pop(k, None)
            if active and v is not None:
                if k == "activeStyle":
                    p["style"] = {**(p.get("style") or {}), **v} if isinstance(v, dict) else p.get("style")
                else:
                    p["className"] = f"{self.text(p.get('className'))} {self.text(v)}".strip()
        for k in ("replace", "state", "prefetch", "scroll", "passHref", "legacyBehavior", "shallow", "locale", "caseSensitive"):
            p.pop(k, None)
        kid = p.get("children")
        if e.props.get("legacyBehavior") or e.props.get("asChild") or isinstance(kid, Elem) and kid.type == "a":
            p.pop("asChild", None)
            if isinstance(kid, Elem):
                return self.draw(kid.copy(**{k: v for k, v in p.items() if k != "children"}, **({"href": url} if kid.type == "a" else {"onClick": Native(lambda a, k: self.go(url))})), up, key, ctx)
        self.host(Elem("a", {**p, "href": url}, e.key, e.span, e.path, "a", e.rep), "a", up, key, ctx)

    # -------------------------------------------------------------------- stores

    def x_create(self, pkg, args, node, env):
        if not pkg.startswith("zustand") and "StyleSheet" not in pkg:
            return MISSING
        if not args:
            return Native(lambda a, k: self.x_create(pkg, a, *self.here))
        return self.store_of(args[0], node, env)

    x_createStore = lambda self, pkg, args, node, env: self.store_of(args[0], node, env) if pkg.startswith("zustand") else self.redux(args[0] if args else None, args[1] if len(args) > 1 and not isinstance(args[1], (Fn, Native, Sym)) else None, node, env)

    def store_of(self, make, node, env):
        t = self.targets.get(id(node))
        o = Obj("", {"state": {}, "name": t.id if isinstance(t, ir.Name) else "store"}, "store")

        def put(a, k):
            n, v = self.here
            x = a[0] if a else None
            cur = o.fields["state"]
            draft = dict(cur)
            if isinstance(x, (Fn, Native)):
                x = self.call(x, [draft], {}, n, v)
                if x is None:
                    x = draft                                # immer: the draft was changed in place
            if isinstance(x, dict):
                diff = {p: y for p, y in x.items() if not self.same_value(cur.get(p, MISSING), y)}
                if diff:
                    o.fields["state"] = {**cur, **x}
                    self.dirty = True
                    for p, y in diff.items():
                        self.note("state", f"{p} = {self.show(y)}", n, v, comp=o.fields["name"], name=p, before=self.show(cur.get(p)))
        o.fields["set"], o.fields["get"] = Native(put, "set"), Native(lambda a, k: o.fields["state"], "get")
        st = self.call(make, [o.fields["set"], o.fields["get"], o], {}, node, env) if isinstance(make, (Fn, Native)) else make
        o.fields["state"] = st if isinstance(st, dict) else {}
        self.stores.append(o)
        return o

    def x_persist(self, pkg, args, node, env):
        return args[0] if args else None

    x_devtools = x_immer = x_subscribeWithSelector = x_persist

    def x_useShallow(self, pkg, args, node, env):
        return args[0] if args else None

    def redux(self, reducer, start, node, env):
        o = Obj("", {"state": start, "reducer": reducer, "name": "store"}, "redux")
        o.fields["state"] = self.reduce(reducer, start, {"type": "@@init"}, node, env)
        self.stores.append(o)
        return o

    def reduce(self, r, state, action, node, env):
        if isinstance(r, dict):
            r = Obj("", {"parts": r}, "reducer")
        if isinstance(r, Obj) and r.tag == "reducer":
            if "parts" in r.fields:
                cur = state if isinstance(state, dict) else {}
                return {k: self.reduce(x, cur.get(k), action, node, env) for k, x in r.fields["parts"].items()}
            if state is None:
                state = r.fields["start"]
            fn = r.fields["cases"].get(action.get("type")) if isinstance(action, dict) and isinstance(action.get("type"), str) else None
            if fn is None:
                return state
            draft = self.deep(state)
            out = self.call(fn, [draft, action], {}, node, env)
            return draft if out is None else out
        if isinstance(r, (Fn, Native)):
            return self.call(r, [state, action], {}, node, env)
        return state

    def deep(self, v, d=0):
        if d > 8:
            return v
        return {k: self.deep(x, d + 1) for k, x in v.items()} if isinstance(v, dict) else [self.deep(x, d + 1) for x in v] if isinstance(v, list) else v

    def dispatch(self, store, action, node, env):
        if isinstance(action, (Fn, Native)):                      # a thunk
            return self.call(action, [Native(lambda a, k: self.dispatch(store, a[0] if a else None, *self.here)), Native(lambda a, k: store.fields["state"])], {}, node, env)
        if isinstance(action, dict):
            self.note("dispatch", f"{self.text(action.get('type'))}" + (f": {self.show(action['payload'])}" if action.get("payload") is not None else ""), node, env)
            old = store.fields["state"]
            new = store.fields["state"] = self.reduce(store.fields["reducer"], old, action, node, env)
            if not self.same_value(old, new):
                self.dirty = True
                if isinstance(old, dict) and isinstance(new, dict):
                    for k in new:
                        a, b = old.get(k), new[k]
                        if a is not b and isinstance(a, dict) and isinstance(b, dict):
                            for p in b:
                                if not self.same_value(a.get(p), b[p]) and self.show(a.get(p)) != self.show(b[p]):
                                    self.note("state", f"{k}.{p} = {self.show(b[p])}", node, env, comp="store", name=f"{k}.{p}", before=self.show(a.get(p)))
        return action

    def x_configureStore(self, pkg, args, node, env):
        a = args[0] if args else {}
        return self.redux(a.get("reducer") if isinstance(a, dict) else None, None, node, env)

    def x_combineReducers(self, pkg, args, node, env):
        return Obj("", {"parts": args[0] if args and isinstance(args[0], dict) else {}}, "reducer")

    x_combineSlices = x_combineReducers

    def x_createSlice(self, pkg, args, node, env):
        a = args[0] if args and isinstance(args[0], dict) else {}
        name, cases, actions = self.text(a.get("name")), {}, {}
        for k, fn in (a.get("reducers") or {}).items() if isinstance(a.get("reducers"), dict) else ():
            prep = fn.get("prepare") if isinstance(fn, dict) else None
            cases[f"{name}/{k}"] = fn.get("reducer") if isinstance(fn, dict) else fn
            actions[k] = self.action(f"{name}/{k}", prep)
        builder = Obj("", {"*cases": cases}, "builder")
        if isinstance(a.get("extraReducers"), (Fn, Native)):
            self.call(a["extraReducers"], [builder], {}, node, env)
        start = a.get("initialState")
        return {"name": name, "actions": actions, "reducer": Obj("", {"start": self.call(start, [], {}, node, env) if isinstance(start, (Fn, Native)) else start, "cases": cases}, "reducer"), "getInitialState": Native(lambda x, k: start), "selectors": {}}

    def action(self, kind, prep=None):
        def make(a, k):
            more = self.call(prep, a, {}, *self.here) if prep is not None else {"payload": a[0] if a else None}
            return {"type": kind, **(more if isinstance(more, dict) else {})}
        return Obj("", {"type": kind, "make": make}, "action")

    def x_createAction(self, pkg, args, node, env):
        return self.action(self.text(args[0]))

    def x_createAsyncThunk(self, pkg, args, node, env):
        kind, fn = self.text(args[0]), args[1] if len(args) > 1 else None

        def make(a, k):
            def run(b, k2):
                send = b[0] if b else None
                n, e = self.here
                self.call(send, [{"type": kind + "/pending", "meta": {"arg": a[0] if a else None}}], {}, n, e)
                v = self.call(fn, [a[0] if a else None, {"dispatch": send, "getState": b[1] if len(b) > 1 else None, "rejectWithValue": Native(lambda x, y: x[0] if x else None)}], {}, n, e)
                act = {"type": kind + "/fulfilled", "payload": v, "meta": {"arg": a[0] if a else None}}
                self.call(send, [act], {}, n, e)
                return {**act, "unwrap": Native(lambda x, y: v)}
            return Native(run, kind)
        return Obj("", {"type": kind, "make": make, **{k: {"type": f"{kind}/{k}", "match": Native(lambda x, y: False)} for k in ("pending", "fulfilled", "rejected")}}, "action")

    def x_useSelector(self, pkg, args, node, env):
        s = next((s for s in reversed(self.stores) if s.tag == "redux"), None)
        s = self.ctx.get("*redux") or s
        if s is None:
            return Sym(self.name_of(node) or "state", "prop")
        return self.call(args[0], [s.fields["state"]], {}, node, env) if args else s.fields["state"]

    x_useAppSelector = x_useSelector

    def x_useDispatch(self, pkg, args, node, env):
        s = self.ctx.get("*redux") or next((s for s in reversed(self.stores) if s.tag == "redux"), None)
        h = self.hook("dispatch", node)
        return h.setdefault("value", Native(lambda a, k: self.dispatch(s, a[0] if a else None, *self.here) if s is not None else None, "dispatch"))

    def x_useStore(self, pkg, args, node, env):
        if args and isinstance(args[0], Obj) and args[0].tag == "store":
            return self.call_obj(args[0], args[1:], {}, node, env)
        return self.ctx.get("*redux") or MISSING

    def x_connect(self, pkg, args, node, env):
        read, act = (args + [None, None])[:2]

        def wrap(a, k):
            def draw(p, k2):
                props = dict(p[0]) if p and isinstance(p[0], dict) else {}
                s = next((s for s in reversed(self.stores) if s.tag == "redux"), None)
                state = s.fields["state"] if s else Sym("state", "prop")
                more = self.call(read, [state, props], {}, *self.here) if isinstance(read, Fn) else {}
                send = Native(lambda x, y: self.dispatch(s, x[0] if x else None, *self.here) if s else None)
                does = self.call(act, [send, props], {}, *self.here) if isinstance(act, Fn) else {n: Native(lambda x, y, f=f: self.call(send, [self.call(f, x, {}, *self.here)], {}, *self.here)) for n, f in (act or {}).items()} if isinstance(act, dict) else {"dispatch": send}
                return Elem(a[0], {**props, **(more if isinstance(more, dict) else {}), **(does if isinstance(does, dict) else {})}, None, None, "", "connected")
            return Native(draw, "connect")
        return Native(wrap)

    def x_atom(self, pkg, args, node, env):
        t = self.targets.get(id(node))
        v = args[0] if args else None
        return Obj("", {"value": v.get("default") if isinstance(v, dict) and "key" in v else v, "name": t.id if isinstance(t, ir.Name) else "atom"}, "atom")

    def x_useAtom(self, pkg, args, node, env):
        a = args[0] if args else None
        if not isinstance(a, Obj) or a.tag != "atom":
            return [Sym("atom", "prop"), Sym("setAtom")]
        v = a.fields["value"]
        if isinstance(v, Fn):
            v = self.call(v, [Native(lambda x, k: self.x_useAtom(pkg, x, node, env)[0])], {}, node, env)

        def put(x, k):
            n, e = self.here
            new = self.call(x[0], [a.fields["value"]], {}, n, e) if x and isinstance(x[0], (Fn, Native)) else x[0] if x else None
            if not self.same_value(a.fields["value"], new):
                self.note("state", f"{a.fields['name']} = {self.show(new)}", n, e, comp="atom", name=a.fields["name"], before=self.show(a.fields["value"]))
                a.fields["value"], self.dirty = new, True
        return [v, Native(put, "set")]

    x_useRecoilState = x_useAtom

    def x_useAtomValue(self, pkg, args, node, env):
        return self.x_useAtom(pkg, args, node, env)[0]

    def x_useSetAtom(self, pkg, args, node, env):
        return self.x_useAtom(pkg, args, node, env)[1]

    x_useRecoilValue, x_useSetRecoilState = x_useAtomValue, x_useSetAtom

    # --------------------------------------------------------------------- forms

    def x_useForm(self, pkg, args, node, env):
        h = self.hook("form", node)
        if h["new"]:
            o = args[0] if args and isinstance(args[0], dict) else {}
            d = o.get("defaultValues") or o.get("initialValues")
            h["name"], h["value"] = "form values", dict(d) if isinstance(d, dict) else {}

            def put(name, v):
                if not self.same_value(h["value"].get(name), v):
                    h["value"] = {**h["value"], name: v}
                    self.dirty = True
                    self.note("state", f"{name} = {self.show(v)}", *self.here, comp="form", name=name, before="")

            def register(a, k):
                n = self.text(a[0] if a else "")
                return {"name": n, "value": h["value"].get(n, "") if not isinstance(h["value"].get(n), bool) else None, "onChange": Native(lambda x, k: put(n, self.event_value(x[0] if x else None))), "onBlur": Native(lambda x, k: None)}

            def submit(a, k):
                return Native(lambda x, k2: (self.call(a[0], [dict(h["value"]), x[0] if x else None], {}, *self.here) if a else None), "submit")

            def watch(a, k):
                return h["value"].get(a[0]) if a and isinstance(a[0], str) else [h["value"].get(x) for x in a[0]] if a and isinstance(a[0], list) else dict(h["value"])

            def reset(a, k):
                h["value"], self.dirty = dict(a[0]) if a and isinstance(a[0], dict) else dict(d) if isinstance(d, dict) else {}, True
            quiet = Native(lambda a, k: None)
            h["api"] = {"register": Native(register), "handleSubmit": Native(submit), "onSubmit": Native(submit), "watch": Native(watch), "getValues": Native(watch), "reset": Native(reset), "setValue": Native(lambda a, k: put(self.text(a[0]), a[1] if len(a) > 1 else None)), "setFieldValue": Native(lambda a, k: put(self.text(a[0]), a[1])),
                        "control": Obj("", {"put": put, "h": h}, "control"), "setError": quiet, "clearErrors": quiet, "trigger": Native(lambda a, k: True), "setFocus": quiet, "unregister": quiet, "getInputProps": Native(register), "formState": {"errors": {}, "isSubmitting": False, "isValid": True, "isDirty": False, "dirtyFields": {}, "touchedFields": {}, "isSubmitSuccessful": False, "isLoading": False}}
        return {**h["api"], "values": h["value"], "errors": {}}

    def event_value(self, x):
        t = x.get("target") if isinstance(x, dict) else None
        if isinstance(t, N):
            return self.dom_get(t, "checked", None, None) if t.attrs.get("type") == "checkbox" else self.value_of(t)
        return x

    def x_useFormContext(self, pkg, args, node, env):
        return self.ctx.get("*form") or self.x_useForm(pkg, [], node, env)

    def x_useController(self, pkg, args, node, env):
        a = args[0] if args and isinstance(args[0], dict) else {}
        return self.field(a, self.text(a.get("name")))

    def field(self, p, name):
        c = p.get("control") or (self.ctx.get("*form") or {}).get("control")
        get = c.fields["h"]["value"].get(name) if isinstance(c, Obj) and c.tag == "control" else None
        put = c.fields["put"] if isinstance(c, Obj) and c.tag == "control" else lambda n, v: None
        return {"field": {"name": name, "value": get if get is not None else p.get("defaultValue", ""), "onChange": Native(lambda x, k: put(name, self.event_value(x[0] if x else None))), "onBlur": Native(lambda a, k: None), "ref": None}, "fieldState": {"invalid": False, "error": None, "isDirty": False}, "formState": {"errors": {}, "isSubmitting": False}}

    # ---------------------------------------------------------------- odds and ends

    def x_useTranslation(self, pkg, args, node, env):
        t = Native(self.translate, "t")
        return {"t": t, "i18n": Obj("", {"*quiet": "i18n", "language": "en", "changeLanguage": Native(lambda a, k: None)}, "quiet"), "ready": True}

    def x_useTranslations(self, pkg, args, node, env):
        return Native(self.translate, "t")

    def translate(self, a, k):
        s = a[0] if a else ""
        o = next((x for x in a[1:] if isinstance(x, dict)), {})
        if isinstance(a[1] if len(a) > 1 else None, str):
            return a[1]
        if isinstance(o.get("defaultValue"), str):
            return o["defaultValue"]
        if not isinstance(s, str):
            return s
        hit = self.p.once("messages", self.messages).get(s.split(":")[-1])
        if hit:
            return hit
        return s if " " in s else re.sub(r"(?<=[a-z])(?=[A-Z])|[_-]", " ", s.split(".")[-1]).strip().capitalize()

    def messages(self):
        """locales/en/common.json -> {"login.title": "Sign in"}"""
        import json
        out: dict = {}

        def add(v, pre):
            for k, x in v.items():
                if isinstance(x, dict):
                    add(x, f"{pre}{k}.")
                elif isinstance(x, str):
                    out.setdefault(pre + k, x)
        for p, size in self.p.files:
            if size < 400_000 and re.search(r"(^|/)(en|en[-_]US|en[-_]GB)(/[\w-]+)?\.json$", p) and re.search(r"local|lang|i18n|trans|messages", p, re.I):
                try:
                    v = json.loads(self.read(p) or "")
                    if isinstance(v, dict):
                        add(v, "")
                except ValueError:
                    pass
        return out

    def read(self, path):
        from .. import ingest
        try:
            return ingest.read_source(self.p.root, path)
        except OSError:
            return None

    def x_useTheme(self, pkg, args, node, env):
        def put(a, k):
            v = self.call(a[0], [self.theme["theme"]], {}, *self.here) if a and isinstance(a[0], Fn) else a[0] if a else "light"
            self.theme["theme"], self.dirty = v, True
            self.note("state", f"theme = {self.show(v)}", *self.here, comp="theme", name="theme", before="")
        return {"theme": self.theme["theme"], "resolvedTheme": self.theme["theme"], "setTheme": Native(put), "systemTheme": "light", "themes": ["light", "dark"], "palette": Sym("palette"), "breakpoints": Obj("", {"*quiet": "breakpoints"}, "quiet"), "colors": Sym("colors"), "spacing": Native(lambda a, k: (a[0] if a and isinstance(a[0], (int, float)) else 1) * 8)} if "styled" not in pkg and "emotion" not in pkg else self.ctx.get("*theme") or Sym("theme")

    def x_useMediaQuery(self, pkg, args, node, env):
        return False

    def x_useToast(self, pkg, args, node, env):
        t = Native(lambda a, k: self.toast(a[0] if a else "", "info", *self.here))
        return t if "chakra" in pkg else {"toast": t, "toasts": [], "dismiss": Native(lambda a, k: None)}

    def x_useSnackbar(self, pkg, args, node, env):
        return {"enqueueSnackbar": Native(lambda a, k: self.toast(a[0] if a else "", "info", *self.here)), "closeSnackbar": Native(lambda a, k: None)}

    def x_useInView(self, pkg, args, node, env):
        return True if "motion" in pkg else {"ref": None, "inView": True}

    def x_useAnimation(self, pkg, args, node, env):
        return Obj("", {"*quiet": "animation"}, "quiet")

    x_useAnimationControls = x_useAnimate = x_useAnimation

    def x_useDisclosure(self, pkg, args, node, env):
        h = self.hook("state", node)
        if h["new"]:
            h["name"], h["value"] = "isOpen", False
        sets = {k: Native(lambda a, kw, v=v: self.set_hook(h, not h["value"] if v is None else v, *self.here), k) for k, v in (("onOpen", True), ("onClose", False), ("onToggle", None), ("open", True), ("close", False), ("toggle", None), ("onOpenChange", None))}
        return [h["value"], sets] if "mantine" in pkg else {"isOpen": h["value"], **sets}

    def date_fns(self, leaf, args):
        a = args[0] if args else None
        d = a if isinstance(a, Obj) and a.tag == "date" else self.date([a]) if isinstance(a, (str, int)) else None
        if d is None or d.fields.get("t") is None:
            return a if isinstance(a, Sym) else Sym("date")
        t = d.fields["t"]
        if leaf in ("format", "formatDate") and len(args) > 1 and isinstance(args[1], str):
            py = {"yyyy": "%Y", "MMMM": "%B", "MMM": "%b", "MM": "%m", "dd": "%d", "EEEE": "%A", "EEE": "%a", "HH": "%H", "hh": "%I", "mm": "%M", "ss": "%S"}
            names = {"d": str(t.day), "M": str(t.month), "h": str(t.hour % 12 or 12), "a": "AM" if t.hour < 12 else "PM", "PPP": f"{t:%B} {t.day}, {t.year}", "PP": f"{t:%b} {t.day}, {t.year}", "P": f"{t:%m/%d/%Y}", "p": f"{t.hour % 12 or 12}:{t:%M} {t:%p}"}
            return re.sub(r"'([^']*)'|([A-Za-z])\2*", lambda m: m[1] if m[1] is not None else names.get(m[0]) or (t.strftime(py[m[0]]) if m[0] in py else m[0]), args[1][:80])
        if leaf in ("parseISO", "toDate", "startOfDay", "endOfDay"):
            return d
        if re.match(r"(add|sub)(Days|Weeks|Hours|Minutes)$", leaf) and len(args) > 1 and isinstance(args[1], int):
            import datetime
            o = datetime.timedelta(**{leaf[3:].lower(): args[1]})
            try:
                return Obj("", {"t": t + o if leaf[0] == "a" else t - o, "from": None}, "date")
            except OverflowError:
                return d
        return Sym(leaf)

    # -------------------------------------------------------- styled-components

    def e_Call(self, e, env):
        """styled.button`color: ${p => p.color};` - keep the template, its parts depend on the props."""
        if len(e.args) == 1 and isinstance(e.args[0], ir.Template) and not e.kwargs and isinstance(e.fn, (ir.Attr, ir.Call, ir.Name)) and self.is_js(env.path):
            f = self.eval(e.fn, env)
            if isinstance(f, Ext) and re.match(r"(styled-components|@emotion/(styled|react|css)|@linaria|styled-jsx|@mui/material/styles|goober)", f.name):
                return self.tagged(f.name.split(".")[-1], f.name, e.args[0], env)
            if isinstance(f, Obj) and f.tag == "styled":
                return Obj("", {**f.fields, "css": (e.args[0], env)}, "styled")
            args = [self.eval(e.args[0], env)]
            return self.call(f, args, {}, e, env)
        return super().e_Call(e, env)

    def tagged(self, leaf, name, t, env):
        if leaf in ("css", "keyframes", "createGlobalStyle"):
            if leaf == "keyframes":
                self.counter += 1
                k = f"kf{self.counter}"
                self.styles[k] = f"@keyframes {k}{{{self.fill(t, env, {})}}}"
                return k
            return Obj("", {"css": (t, env), "global": leaf == "createGlobalStyle", "tag": None, "base": None}, "styled" if leaf == "createGlobalStyle" else "css")
        return Obj("", {"tag": leaf, "css": (t, env), "base": None}, "styled")

    def fill(self, t, env, props):
        out = []
        for p in t.parts:
            if isinstance(p, str):
                out.append(p)
                continue
            v = self.eval(p, env)
            for _ in range(3):
                if isinstance(v, (Fn, Native)):
                    v = self.call(v, [props], {}, p, env)
            if isinstance(v, Obj) and v.tag == "css":
                v = self.fill(*v.fields["css"], props)
            if isinstance(v, Obj) and v.tag == "styled":
                v = "." + self.styled_class(v, {})
            if isinstance(v, dict):
                v = css_text(v)
            out.append("" if v is None or isinstance(v, (bool, Sym)) else self.text(v))
        return "".join(out)

    def styled_class(self, o, props):
        src = o.fields.get("css")
        if src is None:
            return ""
        css = self.fill(*src, props) if isinstance(src, tuple) else css_text(src)
        import hashlib
        k = "sc" + hashlib.blake2b(css.encode(), digest_size=5).hexdigest()
        if len(self.styles) < 600:
            self.styles[k] = css if o.fields.get("global") else f".{k}{{{css}}}"
        return k

    def styled_call(self, pkg, leaf, args, node, env):
        a = args[0] if args else None
        if pkg.startswith("@mui") and leaf != "styled":
            return MISSING
        if leaf in ("styled", "default"):
            return Obj("", {"tag": a if isinstance(a, str) else None, "base": a if not isinstance(a, str) else None, "css": None}, "styled")
        if leaf == "css" and isinstance(a, dict):
            return self.styled_class(Obj("", {"css": a}), {})
        if isinstance(a, (dict, Fn)) and re.fullmatch(r"[a-z][a-z0-9]*", leaf):
            v = self.call(a, [{"theme": self.ctx.get("*theme") or Sym("theme")}], {}, node, env) if isinstance(a, Fn) else a
            return Obj("", {"tag": leaf, "base": None, "css": v if isinstance(v, dict) else {}}, "styled")
        if leaf == "attrs":
            return Obj("", {"tag": pkg.split(".")[-1], "base": None, "css": None, "attrs": a}, "styled")
        return MISSING

    # ---------------------------------------------------- objects made above

    def attr_hook(self, o, name, node, env):
        if isinstance(o, Obj):
            t, f = o.tag, o.fields
            if t == "http":
                if name in ("interceptors", "defaults"):
                    return Obj("", {"*quiet": name, "headers": {"common": {}}, "request": Obj("", {"*quiet": "i"}, "quiet"), "response": Obj("", {"*quiet": "i"}, "quiet")}, "quiet")
                return Native(lambda a, k: self.client(name, f["base"], a, *self.here), name)
            if t == "store":
                if name == "getState" or name == "get":
                    return f["get"]
                if name == "setState":
                    return f["set"]
                return Native(lambda a, k: Native(lambda b, k2: None), name)
            if t == "redux":
                if name == "dispatch":
                    return Native(lambda a, k: self.dispatch(o, a[0] if a else None, *self.here), "dispatch")
                if name == "getState":
                    return Native(lambda a, k: f["state"])
                return Native(lambda a, k: None)
            if t == "builder":
                def add(a, k):
                    kind = a[0] if a else None
                    kind = kind.get("type") if isinstance(kind, dict) else kind.fields.get("type") if isinstance(kind, Obj) else kind
                    if name == "addCase" and isinstance(kind, str) and len(a) > 1:
                        f["*cases"][kind] = a[1]
                    return o
                return Native(add)
            if t == "action" and name in f:
                return f[name]
            if t == "styled":
                if name == "attrs":
                    return Native(lambda a, k: Obj("", {**f, "attrs": a[0] if a else None}, "styled"))
                return Native(lambda a, k: o)
            if t == "date" and name in ("format", "fromNow", "calendar", "toDate", "add", "subtract", "startOf", "endOf", "valueOf", "isBefore", "isAfter", "isSame", "diff", "toRelative", "toFormat"):
                if name in ("format", "toFormat"):
                    def fmt(a, k):
                        return self.date_fns("format", [o, re.sub(r"Y", "y", re.sub(r"D", "d", re.sub(r"\bddd?d?\b", lambda m: "EEEE" if len(m[0]) == 4 else "EEE", a[0]))) if a and isinstance(a[0], str) else "MMM d, yyyy"])
                    return Native(fmt)
                return Native(lambda a, k: o if name in ("toDate", "add", "subtract", "startOf", "endOf") else Sym(name, "bool" if name.startswith("is") else "", False))
        if isinstance(o, Ext) and o.name in ("styled-components", "@emotion/styled") and name in ("css", "keyframes", "createGlobalStyle"):
            return Ext(f"{o.name}.{name}")
        return super().attr_hook(o, name, node, env)

    def call_obj(self, o, args, kw, node, env):
        a = args[0] if args else None
        if o.tag == "store":
            s = o.fields["state"]
            return self.call(a, [s], {}, node, env) if isinstance(a, (Fn, Native)) else s
        if o.tag == "http":
            return self.client("", o.fields["base"], args, node, env)
        if o.tag == "action":
            return o.fields["make"](args, kw)
        if o.tag == "styled":
            if isinstance(a, (dict, Fn)):
                v = self.call(a, [{"theme": self.ctx.get("*theme") or Sym("theme")}], {}, node, env) if isinstance(a, Fn) else a
                return Obj("", {**o.fields, "css": v if isinstance(v, dict) else {}}, "styled")
            return o
        if o.tag == "reducer":
            return self.reduce(o, a, args[1] if len(args) > 1 else {}, node, env)
        return super().call_obj(o, args, kw, node, env)

    # ================================================================= elements

    def lib_special(self, e, t, up, key, ctx):
        if t.tag != "styled":
            return super().lib_special(e, t, up, key, ctx)
        f = t.fields
        if f.get("global"):
            self.styled_class(t, {"theme": ctx.get("*theme") or Sym("theme")})
            return
        props = {**e.props, "theme": ctx.get("*theme") or Sym("theme")}
        more = f.get("attrs")
        if isinstance(more, (Fn, Native)):
            more = self.call(more, [props], {}, self.site(e), Env(None, e.path))
        given = {**(more if isinstance(more, dict) else {}), **{k: v for k, v in e.props.items() if not k.startswith("$")}}
        cls = self.styled_class(t, props)
        given["className"] = f"{cls} {self.class_text(given.get('className'))}".strip()
        self.element(Elem(given.pop("as", None) or f["tag"] or f["base"], given, e.key, e.span, e.path, e.name, e.rep), up, key, ctx)

    def lib_element(self, name, e, up, key, ctx):
        pkg, leaf = self.split(name)
        p = e.props
        kids = p.get("children")
        if NOTHING.search(name) and leaf != "Header":
            return
        if leaf in ("Routes",):
            return self.e_routes(e, up, key, ctx)
        if leaf == "Switch" and re.search(r"router|wouter", pkg):
            return self.e_switch(e, up, key, ctx)
        if leaf == "Route" and re.search(r"router|wouter", pkg):
            return self.e_route(e, up, key, ctx)
        if leaf == "RouterProvider":
            r = p.get("router")
            if isinstance(r, Obj) and r.tag == "router":
                return self.e_routes(Elem(None, {"*routes": r.fields["routes"]}, None, e.span, e.path, "RouterProvider"), up, key, ctx)
        if leaf == "Outlet" or leaf == "Slot" and pkg == "expo-router":
            chain = ctx.get("*chain")
            if chain:
                return self.follow(chain, {**ctx, "*outlet": p.get("context")}, up, key, ctx.get("*base") or "")
            return self.draw(ctx.get("*child"), up, key, {**ctx, "*child": None})
        if leaf in ("Navigate", "Redirect"):
            return self.redirect(self.text(p.get("to", p.get("href"))), self.site(e), Env(None, e.path))
        if name == "next/link" or leaf in ("Link", "NavLink", "LinkContainer") and re.search(r"router|wouter|next", pkg):
            return self.e_link(e, up, key, ctx, "href" if "next" in name or "expo" in name else "to")
        if name in ("next/image", "next/future/image", "next/legacy/image", "expo-image.Image"):
            q = {k: v for k, v in p.items() if k not in ("priority", "quality", "placeholder", "blurDataURL", "loader", "unoptimized", "sizes", "fill", "layout", "objectFit", "contentFit", "source")}
            if p.get("fill") or p.get("layout") == "fill":
                q["style"] = {"position": "absolute", "inset": 0, "width": "100%", "height": "100%", "objectFit": "cover", **(q["style"] if isinstance(q.get("style"), dict) else {})}
            return self.host(Elem("img", q, e.key, e.span, e.path, "img", e.rep), "img", up, key, ctx)
        if pkg == "react-native-svg":
            tag = "svg" if leaf in ("Svg", "default", "react-native-svg") else leaf[0].lower() + leaf[1:]
            return self.host(Elem(tag, {k: v for k, v in p.items() if not re.match(r"on[A-Z]", k) or k == "onPress"}, e.key, e.span, e.path, leaf, e.rep), tag, up, key, ctx) if tag in SVG else None
        if pkg in ("recharts", "react-chartjs-2", "victory", "@nivo/core") or re.match(r"@nivo/|@tremor/|react-apexcharts|echarts-for-react", pkg):
            return self.chart(leaf, pkg, e, up, key, ctx)
        if NATIVE_PKG.match(name) or pkg == "expo-router":
            return self.native(name, leaf, e, up, key, ctx)
        if ICONS.match(name):
            return self.icon(leaf if leaf not in ("Icon", "default") else name.split("/")[-1], e, up, key, ctx)
        if re.match(r"(framer-motion|motion)(/|\.|$)", name) and re.search(r"(^|\.)(motion|m)\.", name.split("/")[-1]):
            drop = {"initial", "animate", "exit", "transition", "variants", "whileHover", "whileTap", "whileInView", "viewport", "layout", "layoutId", "drag", "dragConstraints", "custom", "onAnimationComplete", "whileFocus", "whileDrag", "dragElastic"}
            q = {k: v for k, v in p.items() if k not in drop}
            return self.host(Elem(leaf, q, e.key, e.span, e.path, leaf, e.rep), leaf, up, key, ctx)
        if leaf == "Provider" and ("redux" in pkg):
            return self.draw(kids, up, key, {**ctx, "*redux": p.get("store")} if isinstance(p.get("store"), Obj) else ctx)
        if leaf == "ThemeProvider" and re.search(r"styled|emotion|mui", pkg):
            return self.draw(kids, up, key, {**ctx, "*theme": p.get("theme")})
        if leaf == "FormProvider" or leaf == "Form" and "hook-form" in pkg:
            return self.draw(kids, up, key, {**ctx, "*form": p})
        if leaf == "Controller":
            keep, self.ctx = self.ctx, ctx
            try:
                f = self.field(p, self.text(p.get("name")))
            finally:
                self.ctx = keep
            return self.draw(self.call(p.get("render"), [f], {}, self.site(e), Env(None, e.path)), up, key, ctx)
        if leaf == "SignedOut" or leaf in ("ClerkLoading",):
            return
        if leaf in ("Trans", "FormattedMessage"):
            return self.draw(kids if kids is not None else self.translate([p.get("i18nKey") or p.get("id") or "", p.get("defaultMessage")], {}), up, key, ctx)
        if GROUPS.match(name):
            return self.group(name, pkg, leaf, e, up, key, ctx)
        if leaf == "Slot":
            return self.slot(p, e, up, key, ctx)
        if leaf in ("ReactMarkdown", "Markdown", "react-markdown", "markdown-to-jsx", "CountUp", "Typewriter") or name in ("react-markdown", "react-countup"):
            n = up.add(N("div", {"class": self.class_text(p.get("className"))}, None, e.span, e.path))
            n.comp = self.parent
            return self.draw(kids if kids is not None else p.get("end"), n, key, ctx)
        if WRAPPER.search(name):
            if isinstance(kids, (Fn, Native)):
                kids = self.call(kids, [Sym("value", "prop")], {}, self.site(e), Env(None, e.path))
            return self.draw(kids, up, key, ctx)
        if UI.match(name) and leaf in PLAIN or UI.match(name) and re.sub(r"^Form|^Modal|^Dialog|^Drawer", "", leaf) in PLAIN:
            return self.plain_ui(name, leaf if leaf in PLAIN else re.sub(r"^Form|^Modal|^Dialog|^Drawer", "", leaf), e, up, key, ctx)
        if UI.match(name) and re.match(r"(Modal|Dialog|Drawer|Backdrop|Snackbar|Collapse|Menu|Popover)", leaf):
            shown = next((p[k] for k in ("open", "isOpen", "opened", "show", "visible", "in") if k in p), leaf not in ("Modal", "Dialog", "Drawer", "Menu", "Popover"))
            if isinstance(shown, Sym) or not self.truthy(shown):
                return
            return self.plain_ui(name, "Card" if leaf in ("Modal", "Dialog", "Drawer", "Menu", "Popover") else "Box", e, up, key, ctx)
        self.box(e, up, key, ctx, leaf, pkg)

    def icon(self, leaf, e, up, key, ctx):
        p = e.props
        word = re.sub(r"^(Fa|Md|Fi|Bs|Ai|Io|Hi|Ri|Tb|Lu|Bi|Ci|Gi|Go|Gr|Im|Si|Vsc|Cg|Pi|Rx)(?=[A-Z])|Icon$|(Outlined?|Rounded|Filled|Sharp|Solid)$", "", self.text(p.get("name") or p.get("icon")) if leaf in ("Ionicons", "MaterialIcons", "Feather", "FontAwesome", "MaterialCommunityIcons", "AntDesign", "Entypo", "FontAwesomeIcon") else leaf).lower().replace("-", "").replace("_", "")
        d = next((path for pat, path in PATHS.items() if re.search(pat, word)), "M5 5h14v14H5zM12 12h.500")
        size = p.get("size") if isinstance(p.get("size"), (int, str)) else 24 if re.match(r"lucide|@tabler|react-feather", self.split(e.type.name if isinstance(e.type, Ext) else "")[0]) else "1em"
        big = not p.get("className") or not re.search(r"\b(h|w|size)-", self.class_text(p.get("className")))
        n = up.add(N("svg", {"viewBox": "0 0 24 24", "fill": "none", "stroke": self.text(p["color"]) if isinstance(p.get("color"), str) else "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "class": self.class_text(p.get("className")), "aria-label": leaf}, [N("path", {"d": d}, None, e.span, e.path)], e.span, e.path))
        if big:
            n.attrs["width"] = n.attrs["height"] = size
        if isinstance(p.get("style"), dict):
            n.attrs["style"] = self.style_of(p["style"])
        for k, v in p.items():
            if re.match(r"on[A-Z]", k) and isinstance(v, (Fn, Native)):
                n.on[{"press": "click"}.get(k[2:].lower(), k[2:].lower())] = [v]
        n.comp, n.rep = self.parent, e.rep

    def slot(self, props, e, up, key, ctx):
        """asChild: give these props to the one child instead of making an element."""
        kid = next(iter(self.flat(props.get("children"))), None)
        if kid is None:
            return self.draw(props.get("children"), up, key, ctx)
        self.element(self.merge(props, kid), up, key, ctx)

    def merge(self, props, kid):
        q = dict(kid.props)
        for k, v in props.items():
            if k in ("children", "asChild"):
                continue
            if k == "className":
                q[k] = " ".join(x for x in (self.class_text(v), self.class_text(q.get(k))) if x)
            elif k == "style" and isinstance(v, dict) and isinstance(q.get(k), dict):
                q[k] = {**v, **q[k]}
            elif re.match(r"on[A-Z]", k) and isinstance(q.get(k), (Fn, Native)) and isinstance(v, (Fn, Native)):
                q[k] = Native(lambda a, kw, one=q[k], two=v: (self.call(one, a, {}, *self.here), self.call(two, a, {}, *self.here))[1])
            else:
                q.setdefault(k, v)
        return Elem(kid.type, q, kid.key, kid.span, kid.path, kid.name, kid.rep)

    # ------------------------------------------- dialogs, tabs, menus, switches...

    def group(self, name, pkg, leaf, e, up, key, ctx):
        kind = re.sub(r"^@radix-ui/react-|^@headlessui/react\.?|^radix-ui\.?|^@base-ui-components/react/?", "", name.rsplit(".", 1)[0] if "." in name.split("/")[-1] else name)
        p = dict(e.props)
        head = "headlessui" in name
        if head:
            bits = name.split("react.")[-1].split(".")
            kind, leaf = bits[0], bits[-1] if len(bits) > 1 else "Root"
            m = re.match(r"(Menu|Listbox|Combobox|Popover|Disclosure|Dialog|Tab|Switch|RadioGroup)(Button|Items?|Options?|Panel|Group|List|Panels|Title|Description|Overlay|Backdrop|Label|Input)?$", kind)
            if m and leaf == "Root" and m[2]:
                kind, leaf = m[1], m[2]
            leaf = {"Button": "Trigger", "Items": "Content", "Options": "Content", "Panel": "Content", "Option": "Item", "Group": "Root", "Panels": "Fragment"}.get(leaf, leaf)
            if kind == "Tab":
                return self.head_tabs(leaf if name.split(".")[-1] != "Tab" else "Trigger", e, up, key, ctx)
            if kind in ("Transition", "TransitionChild") or kind == "Transition" and leaf == "Child":
                if "show" in p and not self.truthy(p["show"]):
                    return
                q = {k: v for k, v in p.items() if not re.match(r"(enter|leave|show|appear|unmount|beforeE|afterL)", k)}
                tag = q.pop("as", None)
                return self.draw(q.get("children"), up, key, ctx) if tag is None or tag == "Fragment" or isinstance(tag, Ext) else self.element(Elem(tag, q, e.key, e.span, e.path, e.name, e.rep), up, key, ctx)
        if name.startswith("cmdk"):
            kind = "command"
        if leaf == "Slot" or kind == "slot" or leaf == "Slottable":
            return self.slot(p, e, up, key, ctx)
        mine = ctx.get("*group") if ctx.get("*group") else None
        if leaf in ("Root", "Provider", "Sub", "Command") or leaf == kind.title().replace("-", "") or kind in ("label", "separator", "visually-hidden", "aspect-ratio"):
            return self.group_root(kind, e, p, up, key, ctx, head)
        if leaf in ("Portal", "Fragment", "Viewport", "ScrollUpButton", "ScrollDownButton", "Arrow", "Anchor", "Collection") and leaf != "Viewport":
            return self.draw(p.get("children"), up, key, ctx) if leaf in ("Portal", "Fragment", "Anchor") else None
        g = mine or {"kind": kind, "open": True, "value": None, "set": lambda v, n, e2: None, "pick": lambda v, n, e2: None, "many": False}
        item = ctx.get("*item")
        props = {k: v for k, v in p.items() if k not in ("asChild", "forceMount", "sideOffset", "align", "side", "alignOffset", "position", "collisionPadding", "onOpenAutoFocus", "onCloseAutoFocus", "onSelect", "onEscapeKeyDown", "onPointerDownOutside", "onInteractOutside", "textValue", "value", "as", "collapsible", "decorative", "delayDuration", "inset", "static", "anchor", "heading")}
        chosen = lambda v: self.same(g["value"], v) if not isinstance(g["value"], list) else any(self.same(x, v) for x in g["value"])
        tag, show, act = "div", True, None
        k = g["kind"]
        if leaf == "Item" and k in ("accordion",):
            v = p.get("value")
            return self.emit("div", {**props, "data-state": "open" if chosen(v) else "closed"}, e, up, key, {**ctx, "*item": v}, p)
        if leaf in ("Trigger", "SubTrigger"):
            tag = "button"
            if k in ("tabs", "accordion"):
                v = p.get("value") if k == "tabs" else item
                on = chosen(v)
                props["data-state"] = ("active" if on else "inactive") if k == "tabs" else "open" if on else "closed"
                act = lambda a, kw: g["pick"](v, *self.here)
            else:
                props["data-state"] = "open" if g["open"] else "closed"
                act = lambda a, kw: g["set"](not g["open"], *self.here)
            props["type"] = "button"
        elif leaf in ("Close", "Cancel", "Action"):
            tag, act = "button", lambda a, kw: g["set"](False, *self.here)
        elif leaf in ("Overlay", "Backdrop"):
            show, act = g["open"], lambda a, kw: g["set"](False, *self.here)
            props["data-state"] = "open"
        elif leaf in ("Content", "SubContent", "Popup", "Positioner", "List") and k != "command" and not (leaf == "List" and k in ("tabs", "navigation-menu")):
            show = chosen(p.get("value")) if k == "tabs" else chosen(item) if k == "accordion" else g["open"]
            if k.startswith("tooltip") or k == "hover-card" or k == "tooltip":
                show = False
            props["data-state"] = "active" if k == "tabs" else "open"
            if FLOATING.search(k) and leaf != "List":
                props["style"] = {"position": "absolute", "zIndex": 50, **(props["style"] if isinstance(props.get("style"), dict) else {})}
            render = props.get("children")
            if isinstance(render, Fn):
                props["children"] = self.call(render, [{"open": g["open"], "close": Native(lambda a, kw: g["set"](False, *self.here)), "active": False, "selected": False}], {}, self.site(e), Env(None, e.path))
        elif leaf in ("Item", "CheckboxItem", "RadioItem", "SubItem"):
            v = p.get("value")
            on = chosen(v) if v is not None else bool(p.get("checked")) and not isinstance(p.get("checked"), Sym)
            props["data-state"] = "checked" if on else "unchecked"
            props["role"] = "menuitem"
            if k in ("radio-group", "toggle-group"):
                tag = "button"
                props["data-state"] = ("checked" if on else "unchecked") if k == "radio-group" else "on" if on else "off"

            def act(a, kw):
                if isinstance(p.get("onSelect"), (Fn, Native)):
                    self.call(p["onSelect"], [v if k == "command" else a[0] if a else None], {}, *self.here)
                if v is not None:
                    g["pick"](v, *self.here)
                if k not in ("radio-group", "toggle-group", "command", "accordion"):
                    g["set"](False, *self.here)
            ctx = {**ctx, "*checked": on}
            if isinstance(props.get("children"), Fn):
                props["children"] = self.call(props["children"], [{"active": False, "selected": on, "focus": False, "checked": on}], {}, self.site(e), Env(None, e.path))
        elif leaf in ("Indicator", "ItemIndicator"):
            show, tag = bool(ctx.get("*checked", g.get("checked"))), "span"
        elif leaf == "Value":
            v = g["value"] if g["value"] not in (None, "") else p.get("placeholder")
            names = g.get("names") or {}
            props["children"], tag = p.get("children") if p.get("children") is not None else names.get(v, v) if isinstance(v, str) else v, "span"
        elif leaf == "Title":
            tag = "h2"
        elif leaf == "Description":
            tag = "p"
        elif leaf == "Header" and k == "accordion":
            tag = "h3"
        elif leaf in ("Thumb", "Icon", "ItemText", "Range", "Fallback", "Shortcut"):
            tag = "span"
            if g.get("checked") is not None:
                props["data-state"] = "checked" if g["checked"] else "unchecked"
        elif leaf == "Image":
            return None if not p.get("src") or isinstance(p.get("src"), Sym) else self.emit("img", props, e, up, key, ctx, p)
        elif leaf == "Input":
            tag = "input"
        elif leaf == "Label":
            tag = "label" if head else "div"
        elif leaf == "Empty":
            show = False
        elif leaf == "Link":
            tag = "a"
        elif leaf == "Group" and p.get("heading") is not None:
            kid = props.get("children")
            props["children"] = [Elem("div", {"className": "px-2 py-1 text-xs", "style": {"opacity": .6}, "children": p["heading"]}, None, e.span, e.path, "div"), kid]
        if not show:
            return
        if act is not None:
            old = props.get("onClick")
            props["onClick"] = Native(lambda a, kw: (self.call(old, a, {}, *self.here) if isinstance(old, (Fn, Native)) else None, act(a, kw))[1], "toggle")
        if head and isinstance(p.get("as"), (str, Fn, Ext, Obj)):
            tag = p["as"]
            if isinstance(tag, Ext) and tag.name.endswith("Fragment"):
                return self.slot(props, e, up, key, ctx)
        self.emit(tag, props, e, up, key, ctx, p)

    def emit(self, tag, props, e, up, key, ctx, given):
        if given.get("asChild"):
            return self.slot(props, e, up, key, ctx)
        self.element(Elem(tag, props, e.key, e.span, e.path, e.name, e.rep), up, key, ctx)

    def group_root(self, kind, e, p, up, key, ctx, head):
        """The part that owns the state: controlled by the code's props, or kept here."""
        def run():
            h = self.hook("group", None)
            if h["new"]:
                start = p.get("defaultOpen", p.get("defaultValue", p.get("defaultChecked")))
                h["value"], h["name"] = start, {"tabs": "tab", "select": "value", "accordion": "open item", "checkbox": "checked", "switch": "checked"}.get(kind, "open")
                h["open"] = bool(p.get("defaultOpen"))
            h["props"] = p
            return None
        self.component(Elem(None, p, e.key, e.span, e.path, e.name), N("root"), key + "~", ctx, run, None, e.name or kind)
        inst = self.order[-1]
        h = inst.hooks[0]
        given_open = next((p[k] for k in ("open", "isOpen") if k in p), None)
        opened = self.truthy(given_open) if given_open is not None else h["open"]
        value = p["value"] if "value" in p else p["checked"] if "checked" in p else h["value"]
        many = p.get("type") == "multiple"

        def put_open(v, node, env):
            if given_open is None:
                if h["open"] != v:
                    h["open"], self.dirty = v, True
                    self.note("state", f"{'open' if v else 'closed'}", node, env, comp=inst.name, name="open", before="")
            for k in ("onOpenChange", "onClose"):
                if isinstance(p.get(k), (Fn, Native)) and (k != "onClose" or not v):
                    self.call(p[k], [v], {}, node, env)

        def pick(v, node, env):
            if many:
                cur = value if isinstance(value, list) else []
                v = [x for x in cur if not self.same(x, v)] if any(self.same(x, v) for x in cur) else [*cur, v]
            elif kind == "accordion" and self.same(value, v):
                v = ""
            if "value" not in p and "checked" not in p and not self.same_value(h["value"], v):
                h["value"], self.dirty = v, True
                self.note("state", f"{h['name']} = {self.show(v)}", node, env, comp=inst.name, name=h["name"], before="")
            for k in ("onValueChange", "onCheckedChange", "onChange", "onPressedChange"):
                if isinstance(p.get(k), (Fn, Native)):
                    self.call(p[k], [v], {}, node, env)
        names: dict = {}
        g = {"kind": kind if not head else {"Listbox": "select", "RadioGroup": "radio-group", "Disclosure": "collapsible"}.get(kind, kind.lower()), "open": opened, "value": value, "set": put_open, "pick": pick, "many": many, "names": names}
        inner = {**ctx, "*group": g, "*item": None}
        kids = p.get("children")
        if kind == "select":
            self.option_names(kids, names)
        if isinstance(kids, Fn):
            kids = self.call(kids, [{"open": opened, "checked": value, "close": Native(lambda a, k: put_open(False, *self.here)), "active": False, "selected": False}], {}, self.site(e), Env(None, e.path))
        drop = ("open", "defaultOpen", "onOpenChange", "value", "defaultValue", "onValueChange", "type", "collapsible", "modal", "checked", "onCheckedChange", "defaultChecked", "delayDuration", "asChild", "onClose", "as", "onChange", "static", "dir", "orientation", "decorative", "ratio", "shouldFilter", "activationMode", "pressed", "onPressedChange", "filter", "shouldScaleBackground", "snapPoints", "by")
        rest = {k: v for k, v in p.items() if k not in drop}
        rest["children"] = kids
        if kind in ("checkbox", "switch", "Switch", "toggle"):
            on = self.truthy(value if "pressed" not in p else p["pressed"]) if value is not None or "pressed" in p else False
            g["checked"] = on
            old = rest.get("onClick")
            rest.update({"data-state": ("on" if on else "off") if kind == "toggle" else "checked" if on else "unchecked", "type": "button", "role": "switch", "aria-checked": "true" if on else "false", "onClick": Native(lambda a, k: (self.call(old, a, {}, *self.here) if isinstance(old, (Fn, Native)) else None, pick(not on, *self.here))[1], "toggle")})
            return self.emit("button", rest, e, up, key, {**inner, "*checked": on}, p)
        if kind == "progress" and isinstance(p.get("value"), (int, float)):
            rest["data-value"] = p["value"]
        if kind in ("dialog", "alert-dialog", "popover", "dropdown-menu", "tooltip", "select", "context-menu", "hover-card", "vaul", "menubar") and not rest.get("className") or kind in ("Dialog", "Popover", "Menu", "Listbox", "Combobox", "Disclosure"):
            if kind == "Dialog" and not opened:
                return
            if p.get("className") is None and not isinstance(p.get("as"), str):
                return self.draw(kids, up, key, inner)
        tag = {"label": "label", "Root": "div", "avatar": "span", "menubar": "div"}.get(kind, "div")
        if e.type.name.endswith(".Provider") and kind.startswith("toast") or kind.startswith("toast"):
            return self.draw(kids, up, key, inner) if e.type.name.endswith("Provider") else None
        if e.type.name.endswith((".Provider", ".Sub")):
            return self.draw(kids, up, key, inner)
        self.emit(tag, rest, e, up, key, inner, p)

    def option_names(self, v, names, depth=0):
        for x in self.flat(v):
            if isinstance(x.props.get("value"), str) and x.props.get("children") is not None and "tem" in (x.name or ""):
                names[x.props["value"]] = x.props["children"]
            elif depth < 5:
                self.option_names(x.props.get("children"), names, depth + 1)

    def head_tabs(self, leaf, e, up, key, ctx):
        p = e.props
        if leaf == "Root":
            return self.group_root("tabs", Elem(e.type, {"defaultValue": p.get("defaultIndex", 0), **({"value": p["selectedIndex"]} if "selectedIndex" in p else {}), "onValueChange": p.get("onChange"), **{k: v for k, v in p.items() if k in ("children", "className")}}, e.key, e.span, e.path, "Tab.Group"), {"defaultValue": p.get("defaultIndex", 0), "onValueChange": p.get("onChange"), **{k: v for k, v in p.items() if k in ("children", "className")}}, up, key, {**ctx, "*tab": {"t": 0, "p": 0}}, True)
        g, count = ctx.get("*group") or {}, ctx.get("*tab") or {"t": 0, "p": 0}
        if leaf == "Trigger":
            i = count["t"]
            count["t"] += 1
            on = g.get("value") == i
            q = {k: self.call(v, [{"selected": on}], {}, self.site(e), Env(None, e.path)) if isinstance(v, Fn) and k in ("className", "children") else v for k, v in p.items() if k != "as"}
            return self.element(Elem("button", {**q, "onClick": Native(lambda a, k: g["pick"](i, *self.here), "choose tab")}, e.key, e.span, e.path, "Tab", e.rep), up, key, ctx)
        if leaf == "Content":
            i = count["p"]
            count["p"] += 1
            if g.get("value") != i:
                return
        self.element(Elem("div", {k: v for k, v in p.items() if k != "as"}, e.key, e.span, e.path, e.name), up, key, ctx)

    # ------------------------------------------------------------- MUI and friends

    def plain_ui(self, name, leaf, e, up, key, ctx):
        tag, base = PLAIN[leaf]
        p, style, q = e.props, dict(base), {}
        unit = 4 if re.match(r"@chakra|@mantine|@next|native-base", name) else 8
        sx = p.get("sx") if isinstance(p.get("sx"), dict) else {}
        for k, v in [*p.items(), *sx.items()]:
            if isinstance(v, dict) and (k in SPACE or k in STYLED):            # {base: 2, md: 4}
                v = next((x for n in ("md", "sm", "base", "xs", "lg") if (x := v.get(n)) is not None), None)
            if v is None or isinstance(v, (list, dict, Sym)) and k not in ("children", "className", "value", "checked", "disabled"):
                continue
            if k in SPACE:
                for s in SPACE[k]:
                    style[s] = v * unit if isinstance(v, (int, float)) else v
            elif k in STYLED and isinstance(v, (str, int, float)) and not (k == "color" and v in ("primary", "secondary", "inherit", "default", "error", "success", "info", "warning", "textSecondary")):
                if k in ("width", "w", "height", "h") and isinstance(v, (int, float)) and 0 < v <= 1:
                    v = f"{v * 100:g}%"
                style[STYLED[k]] = re.sub(r"^([a-z]+)\.\d+$", r"\1", v) if isinstance(v, str) else v       # gray.500 -> gray
            elif k in ("children", "className", "id", "value", "placeholder", "type", "name", "disabled", "checked", "href", "src", "alt", "defaultValue", "htmlFor", "title", "rows", "required", "key", "ref", "colSpan", "to") or re.match(r"on[A-Z]|data-|aria-", k):
                q[k] = v
        variant = p.get("variant") if isinstance(p.get("variant"), str) else ""
        if leaf in ("Typography", "Heading", "Title", "Text"):
            size = p.get("level") or p.get("order") or (p.get("as") if isinstance(p.get("as"), str) else None) or variant or p.get("component")
            m = re.search(r"h?([1-6])$", str(size)) if size else None
            tag = f"h{m[1]}" if m else "span" if variant in ("caption", "overline") or leaf == "Text" and "bootstrap" not in name and "antd" in name else tag
        elif leaf == "Button":
            if variant in ("outlined", "outline", "ghost", "text", "link", "light", "subtle", "default"):
                style.update({"background": "none", "color": "#1c5cab", **({"border": 0} if variant in ("ghost", "text", "link", "subtle") else {})})
            q["children"] = [x for x in (p.get("startIcon") or p.get("leftIcon") or p.get("icon"), p.get("children"), p.get("endIcon") or p.get("rightIcon")) if x is not None]
            if p.get("htmlType"):
                q["type"] = p["htmlType"]
        elif leaf in ("Checkbox", "Radio", "Switch"):
            q["type"] = "radio" if leaf == "Radio" else "checkbox"
            kids = q.pop("children", None)
            if kids is not None:
                q = {"children": [Elem("input", q, None, e.span, e.path, "input"), kids]}
                tag = "label"
        elif leaf in ("Password", "PasswordInput"):
            q["type"] = "password"
        elif leaf in ("TextField", "FormControlLabel") or tag == "input" and p.get("label") is not None:
            ctl = p.get("control") if leaf == "FormControlLabel" else Elem("select" if p.get("select") else "textarea" if p.get("multiline") else "input", {**q, "style": style, **({"placeholder": p["label"]} if isinstance(p.get("label"), str) and not q.get("placeholder") else {}), "children": q.get("children") if p.get("select") else None}, None, e.span, e.path, "input")
            tag, q, style = "label", {"children": [ctl, p.get("label")] if leaf == "FormControlLabel" else [Elem("small", {"children": p.get("label"), "style": {"display": "block"}}, None, e.span, e.path, "small"), ctl, Elem("small", {"children": p.get("helperText")}, None, e.span, e.path, "small")]}, dict(base) if leaf == "FormControlLabel" else {"display": "block"}
        elif leaf == "Select" and isinstance(p.get("options"), list) or isinstance(p.get("data"), list) and leaf == "Select":
            q["children"] = [Elem("option", {"value": o.get("value"), "children": o.get("label")} if isinstance(o, dict) else {"children": o}, None, e.span, e.path, "option") for o in (p.get("options") or p.get("data"))[:100]]
        elif leaf in ("Grid", "Stack") and p.get("direction") == "row":
            style["flexDirection"] = "row"
        elif leaf == "Grid" and (p.get("item") or "xs" in p or "size" in p):
            style = {"flex": f"1 1 {p['md' if isinstance(p.get('md'), int) else 'xs'] / 12 * 100 - 3:g}%"} if isinstance(p.get("md"), int) or isinstance(p.get("xs"), int) else {"flex": "1 1 auto"}
        if leaf == "Grid" and p.get("templateColumns") is not None:
            style["display"] = "grid"
        link = p.get("component") if isinstance(p.get("component"), (Ext, str)) else p.get("as") if isinstance(p.get("as"), (Ext, str)) else None
        if "to" in q or isinstance(link, Ext) and "ink" in link.name:
            q["href"] = q.pop("to", q.get("href", ""))
            tag = "a"
        elif isinstance(link, str) and re.fullmatch(r"[a-z][a-z0-9]*", link) and tag in ("div", "p", "h2", "span"):
            tag = link
        st = p.get("style")
        q["style"] = {**style, **(st if isinstance(st, dict) else {})}
        self.host(Elem(tag, q, e.key, e.span, e.path, e.name, e.rep), tag, up, key, ctx)

    def chart(self, leaf, pkg, e, up, key, ctx):
        """A chart library draws with real data, so show what kind of chart it is and what it plots."""
        if leaf in ("ResponsiveContainer", "VictoryContainer"):
            return self.draw(e.props.get("children"), up, key, ctx)
        series = []
        for x in self.flat(e.props.get("children")):
            k = x.props.get("dataKey") or x.props.get("name")
            if k is not None and not isinstance(k, (Fn, Native)):
                series.append(f"{self.leaf_of(x)} {self.text(k)}")
        data = e.props.get("data")
        note = "; ".join(([f"data: {self.show(data, 40)}"] if data is not None else []) + series[:8])
        self.box(Elem(None, {}, e.key, e.span, e.path, e.name, e.rep), up, key, ctx, leaf if leaf != "default" else "Chart", f"{pkg}. {note}" if note else pkg)
        up.kids[-1].attrs["data-kind"] = "chart"

    @staticmethod
    def leaf_of(e):
        return (e.name or getattr(e.type, "name", "") or "").split(".")[-1]

    # ----------------------------------------------------------------- React Native

    def native(self, name, leaf, e, up, key, ctx):
        p = e.props
        kids = p.get("children")
        if leaf in ("FlatList", "SectionList", "FlashList"):
            data = p.get("data") if leaf != "SectionList" else [y for s in self.items(p.get("sections")) for y in self.items(self.getattr(s, "data", self.site(e), Env(None, e.path)))]
            site, env = self.site(e), Env(None, e.path)
            rows = [self.sample(x, self.call(p.get("renderItem"), [{"item": x, "index": i, "separators": {}}], {}, site, env)) for i, x in enumerate(self.items(data) if data is not None else [])]
            parts = [x if not isinstance(x, (Fn, Obj)) else Elem(x, {}, None, e.span, e.path, "part") for x in (p.get("ListHeaderComponent"), rows or p.get("ListEmptyComponent"), p.get("ListFooterComponent")) if x is not None]
            return self.host(Elem("div", {"style": {"overflow": "auto", "display": "flex", "flexDirection": "row" if p.get("horizontal") else "column", **self.style_of(p.get("style") or {}), **self.style_of(p.get("contentContainerStyle") or {})}, "children": parts}, e.key, e.span, e.path, leaf, e.rep), "div", up, key, ctx)
        if leaf in ("Stack", "Tabs", "Drawer") and "router" in name:
            self.draw(ctx.get("*child"), up, key, {**ctx, "*child": None})
            if leaf == "Tabs":
                tabs = [x for x in self.flat(kids) if isinstance(x.props.get("name"), str)]
                bar = [Elem("div", {"style": {"flex": 1, "textAlign": "center", "padding": 10, "cursor": "pointer"}, "onClick": Native(lambda a, k, n=x.props["name"]: self.go("/" + re.sub(r"\(.*?\)/?|(^|/)index$", "", n)), "open tab"), "children": (x.props.get("options") or {}).get("title", x.props["name"]) if isinstance(x.props.get("options"), dict) else x.props["name"]}, None, x.span, x.path, "Tab") for x in tabs if not (isinstance(x.props.get("options"), dict) and x.props["options"].get("href", 1) is None)]
                self.host(Elem("div", {"style": {"display": "flex", "borderTop": "1px solid #ccc", "position": "sticky", "bottom": 0, "background": "#fff"}, "children": bar}, None, e.span, e.path, "Tabs"), "div", up, key + "~bar", ctx)
            return
        if name.startswith("expo-router"):
            return self.draw(kids, up, key, ctx)
        short = "Animated." + leaf if ".Animated." in name or "reanimated" in name and leaf in ("View", "Text", "ScrollView", "Image") else leaf
        if short not in NATIVE:
            return self.draw(kids, up, key, ctx) if WRAPPER.search(name) else self.box(e, up, key, ctx, leaf, self.split(name)[0])
        tag, base = NATIVE[short]
        if leaf == "Modal" and "visible" in p and not self.truthy(p["visible"]):
            return
        style = {"display": "flex", "flexDirection": "column", "boxSizing": "border-box", "position": "relative", "minWidth": 0} if tag == "div" and leaf != "Text" else {}
        style |= base
        st = p.get("style")
        if isinstance(st, Fn):
            st = self.call(st, [{"pressed": False}], {}, self.site(e), Env(None, e.path))
        for k, v in {**self.style_of(st or {}), **self.style_of(p.get("contentContainerStyle") or {})}.items():
            if k in ("paddingHorizontal", "marginHorizontal", "paddingVertical", "marginVertical"):
                a, b = ("Left", "Right") if k.endswith("Horizontal") else ("Top", "Bottom")
                style[k[:-10 if a == "Left" else -8] + a] = style[k[:-10 if a == "Left" else -8] + b] = v
            elif k == "lineHeight" and isinstance(v, (int, float)):
                style[k] = f"{v}px"
            elif not k.startswith(("shadow", "elevation", "textShadow", "includeFont", "resizeMode")):
                style[k] = v
            if k in ("borderWidth", "borderBottomWidth", "borderTopWidth"):
                style["borderStyle"] = "solid"
                if k != "borderWidth":
                    style.setdefault("borderWidth", 0)
        q = {"style": style, "children": kids, "className": p.get("className")}
        press = p.get("onPress") or p.get("onPressIn") or p.get("onLongPress")
        if press is not None:
            q["onClick"] = press
        if leaf == "Button":
            q["children"] = p.get("title")
        elif leaf == "TextInput":
            q.pop("children")
            q.update({k: p[k] for k in ("value", "placeholder", "defaultValue") if k in p})
            if p.get("multiline"):
                tag = "textarea"
            if p.get("secureTextEntry") and self.truthy(p["secureTextEntry"]):
                q["type"] = "password"
            q["onChange"] = Native(lambda a, k: self.call(p["onChangeText"], [self.event_value(a[0] if a else None)], {}, *self.here) if "onChangeText" in p else None, "onChangeText")
        elif leaf == "Switch":
            q = {"type": "checkbox", "checked": p.get("value"), "onChange": Native(lambda a, k: self.call(p["onValueChange"], [self.event_value(a[0] if a else None)], {}, *self.here) if "onValueChange" in p else None, "onValueChange")}
        elif tag == "img":
            s = p.get("source")
            q = {"style": style, "src": s.get("uri", "") if isinstance(s, dict) else s}
        if isinstance(kids, Fn):
            q["children"] = self.call(kids, [{"pressed": False}], {}, self.site(e), Env(None, e.path))
        self.host(Elem(tag, q, e.key, e.span, e.path, leaf, e.rep), tag, up, key, ctx)
