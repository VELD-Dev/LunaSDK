// The movie of the example, for the ReLunacy UI editor: export it with the guid
// luna.menu_example into menu/ (screen MainMenu). Its C++ side: src/main.cpp.
var self = this;
var path = String(this);
var menu = _root.mainMenu;
var isOpen = false;
var openedAt = 0;
var previousFocus;
var frames = 0;
var step = 1;

function addEntry() {
    var options = _root.mainOptions;
    for (var i = 0; i < options.length; i++) {
        if (options[i][0] == "luna_example") { return; }
    }
    options.push(["luna_example", "MENU EXAMPLE"]);
}

var prevCreate = _root.CreateOptions;
_root.CreateOptions = function() {
    addEntry();
    return prevCreate.apply(_root, arguments);
};

var prevSelected = _root.OptionSelected;
_root.OptionSelected = function(index) {
    if (_root.mainOptions[index][0] == "luna_example") { self.open(); return; }
    return prevSelected.apply(_root, arguments);
};
addEntry();

function rows() {
    return [["frames", "FRAMES: " + frames], ["step", "STEP: " + step], ["again", "REFRESH"]];
}

function showList(items) {
    _root.mainMenu.luna_example_list.removeMovieClip();
    _root.mainMenu.attachMovie("ListClass", "luna_example_list", 22000, {
        looping: true, selector_bg: "undefined", listArray: items, defListDelta: 40, textBoxes: 1,
        showSelector: true, selectedTextFormat: "titleHighlightTextFormat", unselectedTextFormat: "titleGreyTextFormat",
        textAlignment: ["left"], textBoxArrayIndex: 1, textAutosize: [true], itemScale: 100, defTextWidth: 0
    });
    var list = _root.mainMenu.luna_example_list;
    list._x = 1300;
    list._y = 200;
    list.SetSelection(0);
    GFuncs.MoveMC(list, 640, undefined, false, 0.4);
    GFuncs.FadeMC(list, 100, 0);
}

// The list is built when the menu opens; after that only its texts change, so it doesn't blink.
function show() {
    var items = rows();
    var list = _root.mainMenu.luna_example_list;
    for (var i = 0; i < items.length; i++) {
        list["option_" + i].text_0.text = items[i][1];
        list.SetTextFormat(i);
    }
}

// Called by the C++ code.
function setFrames(value) {
    frames = value;
    if (isOpen) { show(); }
}
function setStep(value) {
    step = value;
    if (isOpen) { show(); }
}

function open() {
    isOpen = true;
    openedAt = getTimer();
    previousFocus = _root.focus;
    _root.focus = "luna_example";
    _root.mainMenu.popupList._visible = _root.mainMenu.popupList2._visible = false;
    showList(rows());
    fscommand("Luna.luna.menu_example.getFrames", path);
}

function close() {
    isOpen = false;
    _root.mainMenu.luna_example_list.removeMovieClip();
    _root.mainMenu.popupList._visible = _root.mainMenu.popupList2._visible = true;
    // Next frame: the game's menu hears this press too.
    this.onEnterFrame = function() { _root.focus = self.previousFocus; delete this.onEnterFrame; };
}

var keys = {};
keys.onKeyDown = function() {
    if (!self.isOpen || getTimer() - self.openedAt < 150) { return; }
    var list = _root.mainMenu.luna_example_list;
    if (PadValues.IsDownPressed()) { list.ChangeSelection(1); }
    else if (PadValues.IsUpPressed()) { list.ChangeSelection(-1); }
    else if (PadValues.IsBackPressed()) { self.close(); }
    else if (PadValues.IsEnterPressed()) {
        if (list._I == 1) { fscommand("Luna.luna.menu_example.setStep", self.path + "|" + (self.step % 5 + 1)); }
        else if (list._I == 2) { fscommand("Luna.luna.menu_example.getFrames", self.path); }
    }
};
Key.addListener(keys);

// Last: from here on, the C++ code may call the functions above.
fscommand("Luna.luna.menu_example.ready", path);
