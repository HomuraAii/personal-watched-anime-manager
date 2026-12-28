APP_STYLE = """
* {
    font-family: "Segoe UI Variable Text", "Microsoft YaHei UI", "Yu Gothic UI", "Segoe UI";
    font-size: 13px;
    color: #21312f;
}

QMainWindow, QDialog {
    background: #f4f3ee;
}

QToolTip {
    background: #172b29;
    color: #ffffff;
    border: 0;
    padding: 6px 9px;
}

#sidebar {
    background: #172b29;
}

#brandMark {
    background: #e76f51;
    color: #ffffff;
    border-radius: 8px;
    font-size: 20px;
    font-weight: 700;
}

#brandTitle {
    color: #f8f4eb;
    font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
    font-size: 19px;
    font-weight: 700;
}

#brandCaption {
    color: #8fb1ab;
    font-size: 10px;
    font-weight: 600;
}

QPushButton[nav="true"] {
    background: transparent;
    color: #bfd0cc;
    border: 0;
    border-radius: 7px;
    text-align: left;
    padding: 12px 14px;
    font-size: 14px;
    font-weight: 500;
}

QPushButton[nav="true"]:hover {
    background: #213d39;
    color: #ffffff;
}

QPushButton[nav="true"][active="true"] {
    background: #e76f51;
    color: #ffffff;
    font-weight: 700;
}

#sidebarImportButton {
    background: transparent;
    color: #d9e5e2;
    border: 1px solid #46615d;
    border-radius: 7px;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 600;
}

#sidebarImportButton:hover {
    background: #24413d;
    border-color: #76a69d;
    color: #ffffff;
}

#sidebarImportButton:disabled {
    color: #708984;
    border-color: #324b47;
}

#sideNote {
    color: #86a39e;
    font-size: 11px;
}

#pageTitle {
    color: #152321;
    font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
    font-size: 27px;
    font-weight: 700;
}

#pageSubtitle {
    color: #71827e;
    font-size: 13px;
}

#surfaceLabel {
    color: #71827e;
    font-size: 12px;
}

QPushButton#primaryButton {
    background: #e76f51;
    color: #ffffff;
    border: 0;
    border-radius: 7px;
    padding: 10px 17px;
    font-weight: 700;
}

QPushButton#primaryButton:hover {
    background: #d85f43;
}

QPushButton#primaryButton:pressed {
    background: #bf4d35;
}

QPushButton#secondaryButton {
    background: #ffffff;
    color: #253936;
    border: 1px solid #d8ded8;
    border-radius: 7px;
    padding: 9px 15px;
    font-weight: 600;
}

QPushButton#secondaryButton:hover {
    border-color: #2a9d8f;
    color: #207e73;
}

QPushButton#seasonHeaderPullButton {
    background: transparent;
    color: #000000;
    border: 1px solid #9eb2ad;
    border-radius: 9px;
    padding: 8px 10px;
    font-weight: 600;
}

QPushButton#seasonHeaderPullButton:hover {
    background: transparent;
    border-color: #2b7f76;
    color: #000000;
}

QPushButton#seasonHeaderPullButton:pressed {
    background: transparent;
    border-color: #176f66;
    color: #000000;
}

QPushButton#seasonHeaderPullButton:disabled {
    background: transparent;
    border-color: #c8d2ce;
    color: #72827e;
}

QPushButton#seasonCleanupButton {
    background: transparent;
    color: #b44736;
    border: 1px solid #dfb8b0;
    border-radius: 9px;
    padding: 8px 10px;
    font-weight: 600;
}

QPushButton#seasonCleanupButton:hover {
    background: transparent;
    border-color: #b44736;
    color: #9f3829;
}

QPushButton#seasonCleanupButton:pressed {
    background: transparent;
    border-color: #8f3023;
    color: #8f3023;
}

QPushButton#dangerButton {
    background: #ffffff;
    color: #b44736;
    border: 1px solid #e5b8af;
    border-radius: 7px;
    padding: 9px 15px;
    font-weight: 600;
}

QPushButton#dangerButton:hover {
    background: #fff3ef;
    border-color: #d66b57;
}

QPushButton#iconButton {
    background: #ffffff;
    color: #243936;
    border: 1px solid #d8ded8;
    border-radius: 7px;
    min-width: 34px;
    min-height: 32px;
    font-size: 19px;
    font-weight: 600;
}

QPushButton#iconButton:hover {
    border-color: #2a9d8f;
    color: #207e73;
}

QPushButton#iconButton:disabled {
    color: #b5bfbb;
    background: #f2f2ee;
}

QPushButton#incrementButton {
    background: rgba(23, 43, 41, 224);
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 70);
    border-radius: 7px;
    font-size: 14px;
    font-weight: 700;
    padding: 0;
}

QPushButton#incrementButton:hover {
    background: #e76f51;
}

QPushButton#incrementButton:disabled {
    background: rgba(23, 43, 41, 150);
    color: #c4d0cd;
}

QPushButton#cardCompleteButton {
    background: #e76f51;
    color: #ffffff;
    border: 0;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
    padding: 0;
}

QPushButton#cardCompleteButton:hover {
    background: #d96345;
}

QFrame#cardBusyOverlay {
    background: rgba(20, 43, 39, 210);
    border: 1px solid rgba(255, 255, 255, 55);
    border-radius: 22px;
}

QComboBox, QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {
    background: #ffffff;
    color: #21312f;
    border: 1px solid #d6ddd7;
    border-radius: 6px;
    padding: 7px 9px;
    selection-background-color: #2a9d8f;
    selection-color: #ffffff;
}

QComboBox:hover, QLineEdit:hover, QPlainTextEdit:hover,
QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #9eb8b2;
}

QComboBox:focus, QLineEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #2a9d8f;
}

QComboBox {
    min-height: 19px;
}

QComboBox QAbstractItemView {
    background: #ffffff;
    color: #21312f;
    border: 1px solid #d6ddd7;
    selection-background-color: #dceee9;
    selection-color: #173d37;
    outline: 0;
}

QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    width: 18px;
    border: 0;
    background: transparent;
}

QScrollArea {
    border: 0;
    background: transparent;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #c5cfca;
    border-radius: 4px;
    min-height: 34px;
}

QScrollBar::handle:vertical:hover {
    background: #9eafaa;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0;
    background: transparent;
}

#animeCard {
    background: #ffffff;
    border: 1px solid #e1e5df;
    border-radius: 8px;
}

#animeCard:hover {
    border: 1px solid #2a9d8f;
    background: #fffefa;
}

#cardTitle {
    color: #182825;
    font-size: 14px;
    font-weight: 700;
}

#cardTitle:hover {
    color: #207e73;
}

#cardMeta {
    color: #647773;
    font-size: 12px;
}

QProgressBar {
    background: #e8ede9;
    border: 0;
    border-radius: 3px;
    max-height: 6px;
    min-height: 6px;
    text-align: center;
}

QProgressBar::chunk {
    background: #2a9d8f;
    border-radius: 3px;
}

#statusBadge {
    color: #ffffff;
    background: #2a9d8f;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 700;
}

#softBadge {
    color: #7d5a15;
    background: #f6e7bd;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}

#detailTitle {
    color: #152321;
    font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
    font-size: 25px;
    font-weight: 700;
}

#detailOriginal {
    color: #70817d;
    font-size: 13px;
}

#sectionTitle {
    color: #243a36;
    font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
    font-size: 15px;
    font-weight: 700;
}

#mutedLabel {
    color: #758681;
    font-size: 12px;
}

#summaryPanel {
    background: #ffffff;
    border: 1px solid #e0e5df;
    border-radius: 8px;
}

#tagChip {
    color: #1d6f66;
    background: #e2f1ed;
    border: 1px solid #c7e3dc;
    border-radius: 7px;
    padding: 5px 9px;
    font-size: 12px;
}

#emptyTitle {
    color: #213532;
    font-size: 20px;
    font-weight: 700;
}

#emptyCaption {
    color: #778883;
    font-size: 13px;
}

#editorSection {
    color: #25413c;
    font-size: 15px;
    font-weight: 700;
}

QLabel[formLabel="true"] {
    color: #536864;
    font-size: 12px;
    font-weight: 600;
}

QFrame#sectionDivider {
    background: #dce3dd;
    max-height: 1px;
    min-height: 1px;
}

#fullImageDialog {
    background: #101918;
}

#fullImageTitle {
    color: #f3f6f4;
    font-size: 16px;
    font-weight: 600;
}

QPushButton#lightCloseButton {
    background: #2a3836;
    color: #ffffff;
    border: 1px solid #435350;
    border-radius: 7px;
    padding: 8px 15px;
}

QPushButton#lightCloseButton:hover {
    background: #3c504d;
}

/* Refined visual system */
QMainWindow, QDialog {
    background: #f6f7f4;
}

#sidebar {
    background: #14322e;
}

#brandMark {
    background: #ef7058;
    border-radius: 11px;
}

#brandTitle {
    color: #ffffff;
    font-size: 20px;
}

#brandCaption {
    color: #91b0aa;
    font-size: 9px;
}

QPushButton[nav="true"] {
    color: #c7d7d3;
    border-radius: 10px;
    padding: 11px 14px;
    font-size: 14px;
}

QPushButton[nav="true"]:hover {
    background: #21443f;
}

QPushButton[nav="true"][active="true"] {
    background: #ef7058;
    color: #ffffff;
}

#sidebarImportButton {
    border-radius: 9px;
    padding: 10px 12px;
}

#pageTitle {
    color: #172724;
    font-size: 30px;
    font-weight: 700;
}

#pageSubtitle, #surfaceLabel {
    color: #768782;
}

QLineEdit, QComboBox, QPlainTextEdit, QSpinBox {
    background: #ffffff;
    border: 1px solid #d7dfda;
    border-radius: 9px;
    padding: 8px 10px;
}

QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QSpinBox:focus {
    border: 1px solid #2b7f76;
}

QComboBox {
    padding-right: 24px;
}

QPushButton#primaryButton, QPushButton#secondaryButton,
QPushButton#dangerButton {
    border-radius: 9px;
    padding: 9px 15px;
}

QPushButton#primaryButton {
    background: #ef7058;
}

QPushButton#primaryButton:hover {
    background: #dd6049;
}

QPushButton#secondaryButton {
    background: #ffffff;
    border: 1px solid #d4ddd7;
}

QPushButton#iconButton {
    background: #ffffff;
    border: 1px solid #d4ddd7;
    border-radius: 9px;
    padding: 0;
}

#animeCard {
    background: #ffffff;
    border: 1px solid #e2e7e3;
    border-radius: 12px;
}

#animeCard:hover {
    border: 1px solid #4f9188;
    background: #ffffff;
}

#cardTitle {
    color: #182a27;
    font-size: 14px;
    font-weight: 700;
}

#cardMeta {
    color: #667873;
    font-size: 12px;
}

QProgressBar {
    background: #e8eeea;
    border-radius: 3px;
    max-height: 6px;
    min-height: 6px;
}

QProgressBar::chunk {
    background: #258c80;
    border-radius: 3px;
}

#statusBadge {
    background: #176f66;
    border-radius: 11px;
    padding: 5px 11px;
}

#softBadge {
    color: #6e521b;
    background: #f5e8c6;
    border: 1px solid #ead8aa;
    border-radius: 11px;
    padding: 4px 10px;
}

#detailTitle {
    color: #142522;
    font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
    font-size: 27px;
}

#sectionTitle {
    color: #213a36;
    font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
    font-size: 15px;
}

#summaryPanel {
    background: #ffffff;
    border: 1px solid #dfe5e0;
    border-radius: 12px;
    padding: 8px;
}

#tagChip {
    color: #205f8d;
    background: #fbfcfd;
    border: 1px solid #bdcad7;
    border-radius: 13px;
    padding: 4px 10px;
    font-size: 12px;
}

#tagCloudScroll {
    background: #fbfcfd;
    border: 1px solid #dbe3ea;
    border-radius: 11px;
}

QScrollArea#tagCloudScroll > QWidget > QWidget {
    background: #fbfcfd;
}

#emptyTitle {
    color: #213633;
    font-size: 21px;
}

#emptyCaption {
    color: #788984;
}

#editorSection {
    color: #213a36;
    font-size: 15px;
}

QFrame#sectionDivider {
    background: #dde4de;
}

QScrollBar:vertical {
    width: 8px;
    margin: 1px;
}

QScrollBar::handle:vertical {
    background: #c2cec9;
    border-radius: 3px;
    min-height: 30px;
}

QDialog#editorDialog {
    background: transparent;
}

QFrame#editorShell {
    background: #f6f7f4;
    border: 1px solid rgba(255, 255, 255, 180);
    border-radius: 18px;
}

QLineEdit, QComboBox, QPlainTextEdit, QSpinBox {
    border-radius: 11px;
}

QDialog#editorDialog QLineEdit:read-only,
QDialog#editorDialog QPlainTextEdit:read-only,
QDialog#editorDialog QSpinBox:read-only {
    background: #e9eeeb;
    color: #52645f;
}

QDialog#editorDialog QComboBox:disabled,
QDialog#editorDialog QSpinBox:disabled {
    background: #e9eeeb;
    color: #52645f;
}

QLabel#bgmFetchStatus {
    color: #6b7d78;
    font-size: 12px;
}

QLabel#bgmFetchStatus[error="true"] {
    color: #b44736;
}

QPushButton#primaryButton, QPushButton#secondaryButton,
QPushButton#dangerButton, QPushButton#iconButton {
    border-radius: 10px;
}

#animeCard {
    border-radius: 15px;
}

#tagCloudScroll, #summaryPanel {
    border-radius: 14px;
}

#sidebarImportButton, QPushButton[nav="true"] {
    border-radius: 11px;
}

QComboBox#styledCombo {
    background: #ffffff;
    border: 1px solid #d7dfda;
    border-radius: 11px;
    min-height: 24px;
    padding: 8px 44px 8px 12px;
}

QComboBox#styledCombo:hover {
    border-color: #a4bbb5;
}

QComboBox#styledCombo:focus,
QComboBox#styledCombo:on {
    border-color: #2b7f76;
}

QLineEdit#seasonYearEdit,
QComboBox#styledCombo[compact="true"] {
    background: #ffffff;
    border: 1px solid #d7dfda;
    border-radius: 9px;
    min-height: 34px;
    max-height: 34px;
}

QLineEdit#seasonYearEdit {
    padding: 0 8px;
}

QComboBox#styledCombo[compact="true"] {
    padding: 0 24px 0 8px;
}

QComboBox#styledCombo[compact="true"]::drop-down {
    width: 26px;
}

QLineEdit#seasonYearEdit:hover,
QComboBox#styledCombo[compact="true"]:hover {
    border-color: #a4bbb5;
}

QLineEdit#seasonYearEdit:focus,
QComboBox#styledCombo[compact="true"]:focus,
QComboBox#styledCombo[compact="true"]:on {
    border-color: #2b7f76;
}

QComboBox#styledCombo::drop-down {
    width: 44px;
    border: 0;
    background: transparent;
}

QComboBox#styledCombo::down-arrow {
    image: none;
    width: 0;
    height: 0;
}

QComboBox#styledCombo QAbstractItemView {
    background: #ffffff;
    border: 1px solid #d7dfda;
    border-radius: 10px;
    padding: 6px;
    outline: 0;
    selection-background-color: #e2efeb;
    selection-color: #173a35;
}

QComboBox#styledCombo QAbstractItemView::item {
    min-height: 34px;
    padding: 0 10px;
    border-radius: 7px;
}

QComboBox#styledCombo QAbstractItemView::item:hover,
QComboBox#styledCombo QAbstractItemView::item:selected {
    background: #e2efeb;
    color: #173a35;
}

QFrame#comboPopup {
    background: transparent;
    border: 0;
}

QFrame#comboPopupCard {
    background: #ffffff;
    border: 1px solid #d6e0da;
    border-radius: 14px;
}

QListWidget#comboPopupList {
    background: transparent;
    border: 0;
    padding: 6px;
    outline: 0;
}

QDialog#compactDialog {
    background: transparent;
}

QFrame#compactDialogCard {
    background: #f8f9f6;
    border: 1px solid rgba(255, 255, 255, 190);
    border-radius: 18px;
}

QLabel#compactDialogTitle {
    color: #1d302d;
    font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
    font-size: 17px;
    font-weight: 700;
}

QLabel#compactDialogMessage {
    color: #465a55;
    font-size: 14px;
    font-weight: 400;
}

QLabel#compactDialogHint {
    color: #6b7d78;
    font-size: 13px;
}

QLabel#dateUnitLabel {
    color: #536864;
    font-size: 14px;
    font-weight: 600;
}

QLabel#ratingValue {
    color: #9a6a1b;
    font-size: 13px;
    font-weight: 600;
}

QToolButton#ratingStar {
    background: transparent;
    border: 0;
    border-radius: 6px;
    padding: 2px;
}

QToolButton#ratingStar:hover {
    background: #fff2d7;
}

QToolButton#clearRatingButton {
    background: transparent;
    border: 0;
    border-radius: 6px;
}

QToolButton#clearRatingButton:hover:enabled {
    background: #e9eeeb;
}

QToolButton#clearRatingButton:disabled {
    background: transparent;
}

QLabel#localOnlyBanner {
    background: #fff2cf;
    color: #80540a;
    border: 1px solid #e4bd61;
    border-radius: 6px;
    padding: 10px 12px;
    font-size: 13px;
    font-weight: 600;
}

QToolButton#accountHelpButton {
    background: transparent;
    border: 0;
    border-radius: 6px;
    padding: 0;
}

QToolButton#accountHelpButton:hover {
    background: #24413d;
}

QLineEdit#sidebarAccountEdit {
    background: #0f2925;
    color: #f4f8f7;
    border: 1px solid #46615d;
    border-radius: 6px;
    padding: 7px 8px;
}

QLineEdit#sidebarAccountEdit:focus {
    border-color: #76a69d;
}

QLabel#boundAccountLabel {
    background: transparent;
    color: #bfd0cc;
    border: 0;
    padding: 7px 0;
    font-weight: 600;
}

QPushButton#sidebarImportButton::menu-indicator {
    image: none;
    width: 0;
}

QMenu#onlineScopeMenu {
    background: #ffffff;
    color: #21312f;
    border: 1px solid #d6ddd7;
    padding: 6px;
}

QMenu#onlineScopeMenu::item {
    border-radius: 4px;
    padding: 7px 24px 7px 8px;
}

QMenu#onlineScopeMenu::item:selected {
    background: #dceee9;
}

QMenu#onlineScopeMenu::indicator {
    width: 14px;
    height: 14px;
}
"""


def refresh_style(widget: object) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()
