from __future__ import annotations

import logging
import math
from pathlib import Path

from PySide6.QtGui import QAction
from PySide6.QtCore import (
    QByteArray,
    QObject,
    QPoint,
    QRect,
    QSize,
    QStandardPaths,
    QThread,
    Signal,
    Slot,
    Qt,
    QTimer,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from watched_anime.bgm_importer import BgmFolderImporter
from watched_anime.bgm_collections import BgmCollectionClient
from watched_anime.bgm_episode_sync import (
    BgmApiError,
    BgmEpisodeClient,
    EpisodeSyncResult,
)
from watched_anime.bgm_season import (
    BgmSeasonClient,
    BgmSeasonImporter,
)
from watched_anime.constants import WATCHED_STATUSES
from watched_anime.models import BgmSyncCandidate, WorkListItem
from watched_anime.repository import WatchedRepository, WorkInput
from watched_anime.ui.dialogs import (
    DetailDialog,
    FullImageDialog,
    WorkEditorDialog,
)
from watched_anime.ui.icons import icon
from watched_anime.ui.feedback_dialogs import (
    SeasonMonthDialog,
    UnmarkedCleanupDialog,
    WatchedResultDialog,
    show_message,
)
from watched_anime.ui.image_loader import ImageLoader
from watched_anime.ui.image_localizer import ImageLocalizer
from watched_anime.ui.theme import refresh_style
from watched_anime.ui.widgets import (
    AnimeCard,
    FlowCanvas,
    StyledComboBox,
    enable_text_selection,
    safe_grab,
)
from watched_anime.ui.window_utils import enable_rounded_window


logger = logging.getLogger(__name__)


class _HoverHelpButton(QToolButton):
    def enterEvent(self, event: object) -> None:
        super().enterEvent(event)
        QToolTip.showText(
            self.mapToGlobal(self.rect().bottomLeft() + QPoint(0, 4)),
            self.toolTip(),
            self,
            self.rect(),
        )

    def leaveEvent(self, event: object) -> None:
        QToolTip.hideText()
        super().leaveEvent(event)


class _CheckableMenu(QMenu):
    def mouseReleaseEvent(self, event: object) -> None:
        action = self.activeAction()
        if action is not None and action.isCheckable():
            action.toggle()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _BgmEpisodeSyncWorker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        token: str,
        candidates: list[BgmSyncCandidate],
    ) -> None:
        super().__init__()
        self._token = token
        self._candidates = candidates

    @Slot()
    def run(self) -> None:
        try:
            client = BgmEpisodeClient(self._token)
            result = client.sync_all(self._candidates)
        except BgmApiError as error:
            self.failed.emit(str(error))
        except Exception:
            logger.exception("同步收看记录至 BGM 时发生异常")
            self.failed.emit("同步失败，请查看日志文件")
        else:
            self.succeeded.emit(result)


class _BgmWatchedWorker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        token: str,
        subject_id: int,
        bgm_subject_id: int,
        ep_status: int,
        rate: int | None,
        comment: str,
    ) -> None:
        super().__init__()
        self._token = token
        self._subject_id = subject_id
        self._bgm_subject_id = bgm_subject_id
        self._ep_status = ep_status
        self._rate = rate
        self._comment = comment

    @Slot()
    def run(self) -> None:
        try:
            client = BgmEpisodeClient(self._token)
            episodes_marked = client.complete_subject(
                self._bgm_subject_id,
                self._ep_status,
                rate=self._rate,
                comment=self._comment,
            )
        except BgmApiError as error:
            self.failed.emit(str(error))
        except Exception:
            logger.exception("标记 BGM 作品为看过时发生异常")
            self.failed.emit("标记看过失败，请查看日志文件")
        else:
            self.succeeded.emit(
                (
                    self._subject_id,
                    self._rate,
                    self._comment,
                    episodes_marked,
                )
            )


class _BgmAddWorkWorker(QObject):
    succeeded = Signal()
    failed = Signal(str)

    def __init__(self, token: str, data: WorkInput) -> None:
        super().__init__()
        self._token = token
        self._data = data

    @Slot()
    def run(self) -> None:
        data = self._data
        try:
            client = BgmEpisodeClient(self._token)
            rate = (
                int(data.rate)
                if 1 <= data.rate <= 10 and float(data.rate).is_integer()
                else None
            )
            private = (
                None if data.is_private not in (0, 1)
                else bool(data.is_private)
            )
            client.set_collection_status(
                data.bgm_subject_id,
                data.watched_status_code,
                rate=rate,
                comment=data.comment,
                ep_status=data.ep_status if data.ep_status > 0 else None,
                vol_status=data.vol_status if data.vol_status > 0 else None,
                private=private,
            )
        except BgmApiError as error:
            self.failed.emit(str(error))
        except Exception:
            logger.exception("新增作品时更新 BGM 收藏状态发生异常")
            self.failed.emit("更新 BGM 收藏状态失败，请查看日志文件")
        else:
            self.succeeded.emit()


class _BgmCollectionImportWorker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, username: str, collection_types: list[int]) -> None:
        super().__init__()
        self._username = username
        self._collection_types = collection_types

    @Slot()
    def run(self) -> None:
        try:
            collections = BgmCollectionClient().fetch_all(
                self._username, self._collection_types
            )
        except BgmApiError as error:
            self.failed.emit(str(error))
        except Exception:
            logger.exception("在线读取 BGM 收藏时发生异常")
            self.failed.emit("在线同步失败，请查看日志文件")
        else:
            self.succeeded.emit(collections)


class _BgmSeasonFetchWorker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, year: int, month: int) -> None:
        super().__init__()
        self._year = year
        self._month = month

    @Slot()
    def run(self) -> None:
        try:
            records = BgmSeasonClient().fetch_month(
                self._year,
                self._month,
            )
        except BgmApiError as error:
            self.failed.emit(str(error))
        except Exception:
            logger.exception("拉取 BGM 当季新番时发生异常")
            self.failed.emit("拉取当季新番失败，请查看日志文件")
        else:
            self.succeeded.emit(records)


class MainWindow(QMainWindow):
    MAX_SEASON_PAGE_SIZE = 30

    NAV_ICONS = {
        1: "fa6s.heart",
        3: "fa6s.play",
        2: "fa6s.circle-check",
        4: "fa6s.pause",
        5: "fa6s.ban",
    }

    def __init__(
        self,
        repository: WatchedRepository,
        image_loader: ImageLoader,
        settings: object,
        *,
        bgm_token: str = "",
    ) -> None:
        super().__init__()
        self.repository = repository
        self.image_loader = image_loader
        self.settings = settings
        self._bgm_token = bgm_token
        self._bgm_sync_thread: QThread | None = None
        self._bgm_sync_worker: _BgmEpisodeSyncWorker | None = None
        self._bgm_watched_thread: QThread | None = None
        self._bgm_watched_worker: _BgmWatchedWorker | None = None
        self._active_watched_subject_id: int | None = None
        self._completing_subject_ids: set[int] = set()
        self._bgm_import_thread: QThread | None = None
        self._bgm_import_worker: _BgmCollectionImportWorker | None = None
        self._bgm_season_thread: QThread | None = None
        self._bgm_season_worker: _BgmSeasonFetchWorker | None = None
        self._pending_season_year = 0
        self._pending_season_month = 0
        self._season_page = 1
        self._season_total_pages = 1
        self._bgm_add_thread: QThread | None = None
        self._bgm_add_worker: _BgmAddWorkWorker | None = None
        self._pending_add_data: WorkInput | None = None
        self._pending_localize_image = False
        self._image_localizer = ImageLocalizer(self)
        self._image_localizer.succeeded.connect(
            self._image_localization_succeeded
        )
        self._image_localizer.failed.connect(
            self._image_localization_failed
        )
        self._watched_result_drafts: dict[int, tuple[int, str]] = {}
        self.current_status_code = int(settings.value("last_status", 1))
        if (
            self.current_status_code <= 0
            or self.current_status_code not in WATCHED_STATUSES
        ):
            self.current_status_code = 1
        self.current_page = 1
        self.total_items = 0
        self.total_pages = 1
        self._pending_scroll_value = 0
        self.nav_buttons: dict[int, QPushButton] = {}
        self._season_mode = False

        self.setWindowTitle("追番簿")
        self.setMinimumSize(980, 680)
        self.resize(1380, 860)
        saved_geometry = settings.value("geometry")
        if isinstance(saved_geometry, QByteArray):
            self.restoreGeometry(saved_geometry)

        central = QWidget()
        self.setCentralWidget(central)
        shell = QHBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        shell.addWidget(self._build_sidebar())
        shell.addWidget(self._build_content(), 1)

        self._restore_page_size()
        self._restore_season_page_size()
        self._restore_season_sort_order()
        self._apply_sort_order("desc")
        self.reload_data()
        enable_text_selection(self)
        self._rounded_window_enabled = False

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(224)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(20, 24, 20, 22)
        layout.setSpacing(9)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        mark = QLabel("番")
        mark.setObjectName("brandMark")
        mark.setFixedSize(42, 42)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setText("")
        mark.setPixmap(icon("fa6s.book-open", "#ffffff").pixmap(QSize(20, 20)))
        brand.addWidget(mark)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        title = QLabel("追番簿")
        title.setObjectName("brandTitle")
        caption = QLabel("ANIME ARCHIVE")
        caption.setObjectName("brandCaption")
        brand_text.addWidget(title)
        brand_text.addWidget(caption)
        brand.addLayout(brand_text)
        brand.addStretch()
        layout.addLayout(brand)
        layout.addSpacing(24)

        for code, label in WATCHED_STATUSES.items():
            if code <= 0:
                continue
            button = QPushButton(label)
            button.setProperty("nav", True)
            button.setProperty("active", code == self.current_status_code)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(icon(self.NAV_ICONS[code], "#bfd0cc"))
            button.setIconSize(QSize(17, 17))
            button.setMinimumHeight(44)
            button.clicked.connect(
                lambda checked=False, value=code: self._switch_status(value)
            )
            self.nav_buttons[code] = button
            layout.addWidget(button)

        layout.addSpacing(8)
        self.season_button = QPushButton("当季新番")
        self.season_button.setProperty("nav", True)
        self.season_button.setProperty("active", False)
        self.season_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.season_button.setIcon(icon("fa6s.calendar-days", "#bfd0cc"))
        self.season_button.setIconSize(QSize(17, 17))
        self.season_button.setMinimumHeight(44)
        self.season_button.clicked.connect(self._switch_to_season)
        layout.addWidget(self.season_button)

        layout.addStretch()
        account_header = QHBoxLayout()
        account_header.setSpacing(5)
        account_label = QLabel("username/UID 绑定")
        account_label.setObjectName("sideNote")
        account_header.addWidget(account_label)
        account_help = _HoverHelpButton()
        account_help.setObjectName("accountHelpButton")
        account_help.setAutoRaise(True)
        account_help.setIcon(icon("fa6s.circle-question", "#bfd0cc"))
        account_help.setIconSize(QSize(16, 16))
        account_help.setFixedSize(26, 26)
        account_help.setCursor(Qt.CursorShape.PointingHandCursor)
        account_help.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        account_help.setToolTip("bgm设置了用户名之后无法使用 UID")
        account_header.addWidget(account_help)
        account_header.addStretch()
        layout.addLayout(account_header)

        saved_username = str(self.settings.value("bgm_username", "") or "")
        self.account_edit_host = QWidget()
        account_row = QHBoxLayout(self.account_edit_host)
        account_row.setContentsMargins(0, 0, 0, 0)
        account_row.setSpacing(6)
        self.bgm_username_edit = QLineEdit(saved_username)
        self.bgm_username_edit.setObjectName("sidebarAccountEdit")
        self.bgm_username_edit.returnPressed.connect(self._bind_bgm_username)
        account_row.addWidget(self.bgm_username_edit, 1)
        bind_button = QPushButton("绑定")
        bind_button.setObjectName("sidebarImportButton")
        bind_button.setFixedWidth(52)
        bind_button.clicked.connect(self._bind_bgm_username)
        account_row.addWidget(bind_button)
        layout.addWidget(self.account_edit_host)

        self.account_bound_host = QWidget()
        bound_row = QHBoxLayout(self.account_bound_host)
        bound_row.setContentsMargins(0, 0, 0, 0)
        bound_row.setSpacing(6)
        self.bound_account_label = QLabel()
        self.bound_account_label.setObjectName("boundAccountLabel")
        self.bound_account_label.setWordWrap(True)
        bound_row.addWidget(self.bound_account_label, 1)
        change_button = QPushButton("更换")
        change_button.setObjectName("sidebarImportButton")
        change_button.setFixedWidth(52)
        change_button.clicked.connect(
            lambda: self._set_bgm_account_editing(True)
        )
        bound_row.addWidget(change_button)
        layout.addWidget(self.account_bound_host)
        self._set_bgm_account_editing(not saved_username, focus=False)

        self.online_scope_button = QPushButton()
        self.online_scope_button.setObjectName("sidebarImportButton")
        self.online_scope_button.setIcon(icon("fa6s.chevron-down", "#d9e5e2"))
        self.online_scope_button.setIconSize(QSize(12, 12))
        scope_menu = _CheckableMenu(self.online_scope_button)
        scope_menu.setObjectName("onlineScopeMenu")
        self.online_scope_button.setMenu(scope_menu)
        self.online_status_actions: dict[int, QAction] = {}
        for code, label in WATCHED_STATUSES.items():
            if code <= 0:
                continue
            action = QAction(label, scope_menu)
            action.setCheckable(True)
            action.setChecked(True)
            action.toggled.connect(self._update_online_scope)
            scope_menu.addAction(action)
            self.online_status_actions[code] = action
        layout.addWidget(self.online_scope_button)

        self.online_import_button = QPushButton("从 BGM 在线同步")
        self.online_import_button.setObjectName("sidebarImportButton")
        self.online_import_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.online_import_button.setIcon(icon("fa6s.cloud-arrow-down", "#d9e5e2"))
        self.online_import_button.setIconSize(QSize(14, 14))
        self.online_import_button.clicked.connect(self._start_online_import)
        layout.addWidget(self.online_import_button)
        self._update_online_scope()

        note = QLabel("本地数据 · SQLite")
        note.setObjectName("sideNote")
        layout.addWidget(note)
        self.import_button = QPushButton("import from bgm")
        self.import_button.setObjectName("sidebarImportButton")
        self.import_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_button.setIcon(icon("fa6s.file-import", "#d9e5e2"))
        self.import_button.setIconSize(QSize(14, 14))
        self.import_button.clicked.connect(self._import_from_bgm)
        layout.addWidget(self.import_button)
        add_button = QPushButton("新增作品")
        add_button.setObjectName("primaryButton")
        add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        add_button.setIcon(icon("fa6s.plus", "#ffffff"))
        add_button.setIconSize(QSize(14, 14))
        add_button.setShortcut("Ctrl+N")
        add_button.clicked.connect(self._add_work)
        layout.addWidget(add_button)
        return sidebar

    def _build_content(self) -> QWidget:
        self.content_stack = QStackedWidget()
        surface = QWidget()
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(18)

        header = QHBoxLayout()
        header.setSpacing(14)
        heading_box = QVBoxLayout()
        heading_box.setSpacing(2)
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        heading_box.addWidget(self.page_title)
        header.addLayout(heading_box)
        header.addStretch()

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索原名或译名")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(
            icon("fa6s.magnifying-glass", "#81918d"),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.search_edit.setFixedWidth(250)
        self.search_edit.textChanged.connect(self._search_changed)
        header.addWidget(self.search_edit)

        sort_label = QLabel("排序")
        sort_label.setObjectName("surfaceLabel")
        header.addWidget(sort_label)
        self.sort_combo = StyledComboBox()
        self.sort_combo.addItem(
            icon("fa6s.arrow-down-wide-short", "#52645f"), "倒序", "desc"
        )
        self.sort_combo.addItem(
            icon("fa6s.arrow-up-wide-short", "#52645f"), "正序", "asc"
        )
        self.sort_combo.setFixedWidth(160)
        self.sort_combo.currentIndexChanged.connect(self._sort_changed)
        header.addWidget(self.sort_combo)
        layout.addLayout(header)

        self.local_only_banner = QLabel(
            "未添加bgm token参数启动，当前只操作本地数据库"
        )
        self.local_only_banner.setObjectName("localOnlyBanner")
        self.local_only_banner.setVisible(not self._bgm_token.strip())
        layout.addWidget(self.local_only_banner)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.page_subtitle = QLabel()
        self.page_subtitle.setObjectName("pageSubtitle")
        toolbar.addWidget(self.page_subtitle)

        self.sync_bgm_button = QPushButton("同步收看记录至 BGM")
        self.sync_bgm_button.setObjectName("secondaryButton")
        self.sync_bgm_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_bgm_button.setIcon(
            icon("fa6s.arrow-up-wide-short", "#52645f")
        )
        self.sync_bgm_button.setIconSize(QSize(13, 13))
        self.sync_bgm_button.clicked.connect(self._start_bgm_sync)
        toolbar.addWidget(self.sync_bgm_button)
        toolbar.addStretch()

        page_size_label = QLabel("每页")
        page_size_label.setObjectName("surfaceLabel")
        toolbar.addWidget(page_size_label)
        self.page_size_combo = StyledComboBox()
        for value in (6, 12, 18, 24, 30, 48):
            self.page_size_combo.addItem(f"{value} 条", value)
        self.page_size_combo.setFixedWidth(136)
        self.page_size_combo.currentIndexChanged.connect(self._page_size_changed)
        toolbar.addWidget(self.page_size_combo)

        self.previous_button = QPushButton()
        self.previous_button.setObjectName("iconButton")
        self.previous_button.setToolTip("上一页")
        self.previous_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.previous_button.setIcon(icon("fa6s.chevron-left", "#52645f"))
        self.previous_button.setIconSize(QSize(13, 13))
        self.previous_button.setFixedSize(36, 34)
        self.previous_button.clicked.connect(self._previous_page)
        toolbar.addWidget(self.previous_button)

        self.page_label = QLabel("1 / 1")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setMinimumWidth(54)
        toolbar.addWidget(self.page_label)

        self.next_button = QPushButton()
        self.next_button.setObjectName("iconButton")
        self.next_button.setToolTip("下一页")
        self.next_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_button.setIcon(icon("fa6s.chevron-right", "#52645f"))
        self.next_button.setIconSize(QSize(13, 13))
        self.next_button.setFixedSize(36, 34)
        self.next_button.clicked.connect(self._next_page)
        toolbar.addWidget(self.next_button)
        layout.addLayout(toolbar)

        self.stack = QStackedWidget()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.grid_host = FlowCanvas(
            horizontal_spacing=18, vertical_spacing=18
        )
        self.grid_layout = self.grid_host.flow_layout
        self.scroll.setWidget(self.grid_host)
        self.stack.addWidget(self.scroll)

        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(30, 80, 30, 80)
        empty_layout.setSpacing(10)
        empty_layout.addStretch()
        self.empty_title = QLabel()
        self.empty_title.setObjectName("emptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_caption = QLabel("从这里记录下一部想看的作品")
        empty_caption.setObjectName("emptyCaption")
        empty_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_button = QPushButton("新增作品")
        empty_button.setObjectName("primaryButton")
        empty_button.setCursor(Qt.CursorShape.PointingHandCursor)
        empty_button.setIcon(icon("fa6s.plus", "#ffffff"))
        empty_button.setIconSize(QSize(14, 14))
        empty_button.clicked.connect(self._add_work)
        empty_layout.addWidget(self.empty_title)
        empty_layout.addWidget(empty_caption)
        empty_layout.addSpacing(8)
        empty_layout.addWidget(
            empty_button, 0, Qt.AlignmentFlag.AlignHCenter
        )
        empty_layout.addStretch()
        self.stack.addWidget(empty)
        layout.addWidget(self.stack, 1)
        self.content_stack.addWidget(surface)
        self.content_stack.addWidget(self._build_season_page())
        return self.content_stack

    def _build_season_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(18)

        self.season_header = QWidget()
        header = QHBoxLayout(self.season_header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(14)
        title = QLabel("当季新番")
        title.setObjectName("pageTitle")
        header.addWidget(title)
        header.addStretch()
        self.season_search_edit = QLineEdit()
        self.season_search_edit.setPlaceholderText("搜索原名或译名")
        self.season_search_edit.setClearButtonEnabled(True)
        self.season_search_edit.addAction(
            icon("fa6s.magnifying-glass", "#81918d"),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.season_search_edit.setFixedWidth(250)
        self.season_search_edit.textChanged.connect(
            self._season_search_changed
        )
        header.addWidget(self.season_search_edit)
        sort_label = QLabel("排序")
        sort_label.setObjectName("surfaceLabel")
        header.addWidget(sort_label)
        self.season_sort_combo = StyledComboBox()
        self.season_sort_combo.addItem(
            icon("fa6s.arrow-down-wide-short", "#52645f"),
            "倒序",
            "desc",
        )
        self.season_sort_combo.addItem(
            icon("fa6s.arrow-up-wide-short", "#52645f"),
            "正序",
            "asc",
        )
        self.season_sort_combo.setFixedWidth(160)
        self.season_sort_combo.currentIndexChanged.connect(
            self._season_sort_changed
        )
        header.addWidget(self.season_sort_combo)
        self.season_header.setVisible(False)
        layout.addWidget(self.season_header)

        self.season_toolbar = QWidget()
        toolbar = QHBoxLayout(self.season_toolbar)
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(8)
        self.season_subtitle = QLabel()
        self.season_subtitle.setObjectName("pageSubtitle")
        toolbar.addWidget(self.season_subtitle)

        self.season_cleanup_button = QPushButton("清理未标记作品")
        self.season_cleanup_button.setObjectName("seasonCleanupButton")
        self.season_cleanup_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.season_cleanup_button.setIcon(
            icon("fa6s.trash-can", "#b44736")
        )
        self.season_cleanup_button.setIconSize(QSize(13, 13))
        self.season_cleanup_button.clicked.connect(
            self._clean_unmarked_subjects
        )
        toolbar.addWidget(self.season_cleanup_button)

        self.season_header_pull_button = QPushButton(
            "从bgm拉取当月新番"
        )
        self.season_header_pull_button.setObjectName(
            "seasonHeaderPullButton"
        )
        self.season_header_pull_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.season_header_pull_button.setIcon(
            icon("fa6s.cloud-arrow-down", "#000000")
        )
        self.season_header_pull_button.setIconSize(QSize(14, 14))
        self.season_header_pull_button.clicked.connect(
            self._pull_season_anime
        )
        toolbar.addWidget(self.season_header_pull_button)
        toolbar.addStretch()
        page_size_label = QLabel("每页")
        page_size_label.setObjectName("surfaceLabel")
        toolbar.addWidget(page_size_label)
        self.season_page_size_combo = StyledComboBox()
        for value in (6, 12, 18, 24, 30):
            self.season_page_size_combo.addItem(f"{value} 条", value)
        self.season_page_size_combo.setFixedWidth(136)
        self.season_page_size_combo.currentIndexChanged.connect(
            self._season_page_size_changed
        )
        toolbar.addWidget(self.season_page_size_combo)

        self.season_previous_button = QPushButton()
        self.season_previous_button.setObjectName("iconButton")
        self.season_previous_button.setToolTip("上一页")
        self.season_previous_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.season_previous_button.setIcon(
            icon("fa6s.chevron-left", "#52645f")
        )
        self.season_previous_button.setIconSize(QSize(13, 13))
        self.season_previous_button.setFixedSize(36, 34)
        self.season_previous_button.clicked.connect(
            self._season_previous_page
        )
        toolbar.addWidget(self.season_previous_button)

        self.season_page_label = QLabel("1 / 1")
        self.season_page_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.season_page_label.setMinimumWidth(54)
        toolbar.addWidget(self.season_page_label)

        self.season_next_button = QPushButton()
        self.season_next_button.setObjectName("iconButton")
        self.season_next_button.setToolTip("下一页")
        self.season_next_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.season_next_button.setIcon(
            icon("fa6s.chevron-right", "#52645f")
        )
        self.season_next_button.setIconSize(QSize(13, 13))
        self.season_next_button.setFixedSize(36, 34)
        self.season_next_button.clicked.connect(self._season_next_page)
        toolbar.addWidget(self.season_next_button)
        self.season_toolbar.setVisible(False)
        layout.addWidget(self.season_toolbar)

        self.season_stack = QStackedWidget()
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(30, 80, 30, 80)
        empty_layout.setSpacing(0)
        empty_layout.addStretch()
        self.season_pull_button = QPushButton("从bgm拉取当季新番")
        self.season_pull_button.setObjectName("primaryButton")
        self.season_pull_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.season_pull_button.setIcon(
            icon("fa6s.cloud-arrow-down", "#ffffff")
        )
        self.season_pull_button.setIconSize(QSize(14, 14))
        self.season_pull_button.setMinimumHeight(42)
        self.season_pull_button.clicked.connect(self._pull_season_anime)
        empty_layout.addWidget(
            self.season_pull_button,
            0,
            Qt.AlignmentFlag.AlignHCenter,
        )
        empty_layout.addStretch()
        self.season_stack.addWidget(empty)

        self.season_scroll = QScrollArea()
        self.season_scroll.setWidgetResizable(True)
        self.season_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.season_grid_host = FlowCanvas(
            horizontal_spacing=18,
            vertical_spacing=18,
        )
        self.season_grid_layout = self.season_grid_host.flow_layout
        self.season_scroll.setWidget(self.season_grid_host)
        self.season_stack.addWidget(self.season_scroll)
        layout.addWidget(self.season_stack, 1)
        return page

    def _restore_page_size(self) -> None:
        saved = int(self.settings.value("page_size", 12))
        index = self.page_size_combo.findData(saved)
        if index < 0:
            index = self.page_size_combo.findData(12)
        self.page_size_combo.blockSignals(True)
        self.page_size_combo.setCurrentIndex(index)
        self.page_size_combo.blockSignals(False)

    def _restore_season_page_size(self) -> None:
        try:
            saved = int(self.settings.value("season_page_size", 12))
        except (TypeError, ValueError):
            saved = 12
        index = self.season_page_size_combo.findData(saved)
        if index < 0:
            index = self.season_page_size_combo.findData(12)
        self.season_page_size_combo.blockSignals(True)
        self.season_page_size_combo.setCurrentIndex(index)
        self.season_page_size_combo.blockSignals(False)

    def _restore_season_sort_order(self) -> None:
        saved = str(self.settings.value("season_sort_order", "desc"))
        index = self.season_sort_combo.findData(saved)
        if index < 0:
            index = self.season_sort_combo.findData("desc")
        self.season_sort_combo.blockSignals(True)
        self.season_sort_combo.setCurrentIndex(index)
        self.season_sort_combo.blockSignals(False)

    def _apply_sort_order(self, order: str) -> None:
        index = self.sort_combo.findData(order)
        if index < 0:
            index = self.sort_combo.findData("desc")
        self.sort_combo.blockSignals(True)
        self.sort_combo.setCurrentIndex(index)
        self.sort_combo.blockSignals(False)

    @property
    def page_size(self) -> int:
        return int(self.page_size_combo.currentData())

    @property
    def sort_order(self) -> str:
        return str(self.sort_combo.currentData())

    @property
    def season_page_size(self) -> int:
        return min(
            int(self.season_page_size_combo.currentData()),
            self.MAX_SEASON_PAGE_SIZE,
        )

    @property
    def season_sort_order(self) -> str:
        return str(self.season_sort_combo.currentData())

    def _switch_status(self, status_code: int) -> None:
        if not self._season_mode and status_code == self.current_status_code:
            return
        self._season_mode = False
        self.current_status_code = status_code
        self.content_stack.setCurrentIndex(0)
        self.current_page = 1
        self.settings.setValue("last_status", status_code)
        self.reload_data()

    def _switch_to_season(self) -> None:
        if self._season_mode:
            return
        self._season_mode = True
        self.reload_season_data()
        self._refresh_navigation()
        self.content_stack.setCurrentIndex(1)

    def _season_previous_page(self) -> None:
        if self._season_page > 1:
            self._season_page -= 1
            self.reload_season_data()

    def _season_next_page(self) -> None:
        if self._season_page < self._season_total_pages:
            self._season_page += 1
            self.reload_season_data()

    def _season_page_size_changed(self) -> None:
        self._season_page = 1
        self.settings.setValue("season_page_size", self.season_page_size)
        self.reload_season_data()

    def _season_search_changed(self) -> None:
        self._season_page = 1
        self.reload_season_data()

    def _season_sort_changed(self) -> None:
        self._season_page = 1
        self.settings.setValue(
            "season_sort_order",
            self.season_sort_order,
        )
        self.reload_season_data()

    def _page_size_changed(self) -> None:
        self.current_page = 1
        self.settings.setValue("page_size", self.page_size)
        self.reload_data()

    def _search_changed(self) -> None:
        self.current_page = 1
        self.reload_data()

    def _sort_changed(self) -> None:
        self.current_page = 1
        self.reload_data()

    def _previous_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self.reload_data()

    def _next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.reload_data()

    def _refresh_navigation(self) -> None:
        counts = self.repository.status_counts()
        for code, label in WATCHED_STATUSES.items():
            if code <= 0:
                continue
            button = self.nav_buttons[code]
            is_active = (
                not self._season_mode
                and code == self.current_status_code
            )
            button.setText(f"{label}    {counts.get(code, 0)}")
            button.setProperty("active", is_active)
            button.setIcon(
                icon(
                    self.NAV_ICONS[code],
                    "#ffffff" if is_active else "#bfd0cc",
                )
            )
            refresh_style(button)
        self.season_button.setProperty("active", self._season_mode)
        self.season_button.setIcon(
            icon(
                "fa6s.calendar-days",
                "#ffffff" if self._season_mode else "#bfd0cc",
            )
        )
        refresh_style(self.season_button)

    def _clear_cards(self) -> None:
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _clear_season_cards(self) -> None:
        while self.season_grid_layout.count():
            item = self.season_grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def reload_season_data(self) -> None:
        search = self.season_search_edit.text().strip()
        items, total = self.repository.list_season_subjects(
            self._season_page,
            self.season_page_size,
            search=search,
            sort_order=self.season_sort_order,
        )
        has_any = self.repository.count_season_subjects() > 0
        self._season_total_pages = max(
            1,
            math.ceil(total / self.season_page_size),
        )
        if self._season_page > self._season_total_pages:
            self._season_page = self._season_total_pages
            items, total = self.repository.list_season_subjects(
                self._season_page,
                self.season_page_size,
                search=search,
                sort_order=self.season_sort_order,
            )
        self.season_header.setVisible(has_any)
        self.season_toolbar.setVisible(has_any)
        self.season_subtitle.setText(f"共 {total} 部作品")
        self.season_page_label.setText(
            f"{self._season_page} / {self._season_total_pages}"
        )
        self.season_previous_button.setEnabled(self._season_page > 1)
        self.season_next_button.setEnabled(
            self._season_page < self._season_total_pages
        )
        self._clear_season_cards()
        for item in items:
            card = AnimeCard(
                item,
                self.image_loader,
                self.season_grid_host,
            )
            card.detail_requested.connect(self._open_detail)
            card.image_requested.connect(self._open_image)
            self.season_grid_layout.addWidget(card)
        if has_any and not items:
            empty_label = QLabel("没有找到匹配的作品")
            empty_label.setObjectName("emptyTitle")
            self.season_grid_layout.addWidget(empty_label)
        self.season_stack.setCurrentIndex(1 if has_any else 0)
        self.season_grid_layout.activate()
        self.season_grid_host.update_content_height(
            self.season_scroll.viewport().width()
        )
        QTimer.singleShot(0, self._refresh_season_grid_height)

    def _refresh_season_grid_height(self) -> None:
        self.season_grid_layout.activate()
        self.season_grid_host.update_content_height(
            self.season_scroll.viewport().width()
        )

    def reload_data(self, *, preserve_scroll: bool = False) -> None:
        scroll_value = (
            self.scroll.verticalScrollBar().value()
            if preserve_scroll
            else 0
        )
        self._pending_scroll_value = scroll_value
        self._refresh_navigation()
        self.sync_bgm_button.setVisible(self.current_status_code == 3)
        search = self.search_edit.text().strip()
        items, total = self.repository.list_by_status(
            self.current_status_code,
            self.current_page,
            self.page_size,
            search=search,
            sort_order=self.sort_order,
        )
        self.total_items = total
        self.total_pages = max(1, math.ceil(total / self.page_size))
        if self.current_page > self.total_pages:
            self.current_page = self.total_pages
            items, total = self.repository.list_by_status(
                self.current_status_code,
                self.current_page,
                self.page_size,
                search=search,
                sort_order=self.sort_order,
            )
            self.total_items = total

        label = WATCHED_STATUSES[self.current_status_code]
        self.page_title.setText(label)
        self.page_subtitle.setText(f"共 {total} 部作品")
        self.page_label.setText(f"{self.current_page} / {self.total_pages}")
        self.previous_button.setEnabled(self.current_page > 1)
        self.next_button.setEnabled(self.current_page < self.total_pages)

        self._clear_cards()
        for item in items:
            self._add_card(item)

        self.empty_title.setText(
            "没有找到匹配的作品"
            if search
            else f"「{label}」里还没有作品"
        )
        self.stack.setCurrentIndex(0 if items else 1)
        self.grid_layout.activate()
        self.grid_host.update_content_height(self.scroll.viewport().width())
        QTimer.singleShot(0, self._refresh_grid_height)
        self.scroll.verticalScrollBar().setValue(scroll_value)

    def _refresh_grid_height(self) -> None:
        self.grid_layout.activate()
        self.grid_host.update_content_height(self.scroll.viewport().width())
        scroll_bar = self.scroll.verticalScrollBar()
        scroll_bar.setValue(
            min(self._pending_scroll_value, scroll_bar.maximum())
        )

    def _add_card(self, item: WorkListItem) -> None:
        card = AnimeCard(item, self.image_loader, self.grid_host)
        if item.subject_id in self._completing_subject_ids:
            card.set_completing(True)
        card.increment_requested.connect(self._increment_episode)
        card.complete_requested.connect(self._open_watched_result)
        card.detail_requested.connect(self._open_detail)
        card.image_requested.connect(self._open_image)
        self.grid_layout.addWidget(card)

    def _increment_episode(self, subject_id: int) -> None:
        updated, message = self.repository.increment_episode(subject_id)
        if not updated:
            show_message(self, "无法增加集数", message, "info")
            return
        self.reload_data()

    def _open_watched_result(self, subject_id: int) -> None:
        if self._bgm_operation_running():
            show_message(
                self,
                "正在同步",
                "请等待当前 BGM 操作完成后再试。",
                "info",
            )
            return
        detail = self.repository.get_detail(subject_id)
        if detail is None:
            show_message(self, "无法标记看过", "没有找到这部作品。", "warning")
            return
        total_episodes = detail.subject.total_episodes
        if total_episodes <= 0 or detail.record.ep_status != total_episodes:
            show_message(
                self,
                "无法标记看过",
                "已完成集数等于总集数后才能执行此操作。",
                "info",
            )
            return
        if self._bgm_token.strip() and detail.subject.bgm_subject_id is None:
            show_message(
                self,
                "无法标记看过",
                "请先在编辑作品中填写 BGM 条目 ID。",
                "warning",
            )
            return

        draft = self._watched_result_drafts.get(subject_id)
        if draft is not None:
            initial_rate, initial_comment = draft
        else:
            current_rate = detail.record.rate
            initial_rate = (
                int(current_rate)
                if 1 <= current_rate <= 10 and current_rate.is_integer()
                else -1
            )
            initial_comment = detail.record.comment
        dialog = WatchedResultDialog(
            self,
            detail.subject.name_cn or detail.subject.name,
            initial_rate=initial_rate,
            initial_comment=initial_comment,
        )
        if dialog.exec() != dialog.DialogCode.Accepted:
            self._watched_result_drafts[subject_id] = dialog.draft
            return

        self._watched_result_drafts[subject_id] = dialog.draft
        if not self._bgm_token.strip():
            try:
                self.repository.complete_work(
                    subject_id, rate=dialog.rate, comment=dialog.comment
                )
            except Exception as error:
                logger.exception("本地标记看过失败")
                show_message(self, "保存失败", str(error), "error")
                return
            self._watched_result_drafts.pop(subject_id, None)
            self.reload_data(preserve_scroll=True)
            show_message(
                self,
                "已标记为看过",
                "本地数据已更新，未操作 BGM。",
                "info",
            )
            return

        self.sync_bgm_button.setEnabled(False)
        self.sync_bgm_button.setText("正在标记看过...")
        self._active_watched_subject_id = subject_id
        self._set_card_completing(subject_id, True)
        thread = QThread(self)
        worker = _BgmWatchedWorker(
            self._bgm_token,
            subject_id,
            detail.subject.bgm_subject_id,
            detail.record.ep_status,
            dialog.rate,
            dialog.comment,
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(self._bgm_watched_succeeded)
        worker.failed.connect(self._bgm_watched_failed)
        worker.succeeded.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.succeeded.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._bgm_watched_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._bgm_watched_thread = thread
        self._bgm_watched_worker = worker
        thread.start()

    def _open_detail(self, subject_id: int) -> None:
        source_rect, source_pixmap = self._motion_source(subject_id)
        dialog = DetailDialog(
            self.repository,
            self.image_loader,
            subject_id,
            self,
            source_rect=source_rect,
            source_pixmap=source_pixmap,
        )
        dialog.exec()
        if not dialog.data_changed:
            return
        if self._season_mode:
            self.reload_season_data()
            self._refresh_navigation()
        else:
            self.reload_data(preserve_scroll=True)

    def _open_image(
        self, subject_id: int, image_url: str, title: str
    ) -> None:
        source_rect, source_pixmap = self._motion_source(
            subject_id, poster_only=True
        )
        FullImageDialog(
            self.image_loader,
            image_url,
            title,
            self,
            source_rect=source_rect,
            source_pixmap=source_pixmap,
        ).exec()

    def _motion_source(
        self, subject_id: int, *, poster_only: bool = False
    ) -> tuple[QRect | None, object | None]:
        for host in (self.grid_host, self.season_grid_host):
            for card in host.findChildren(AnimeCard):
                if card.item.subject_id != subject_id:
                    continue
                widget = card.poster if poster_only else card
                increment_was_visible = card.increment_button.isVisible()
                if not poster_only:
                    card.increment_button.hide()
                pixmap = safe_grab(widget)
                if not poster_only and increment_was_visible:
                    card.increment_button.show()
                origin = widget.mapToGlobal(QPoint(0, 0))
                return QRect(origin, widget.size()), pixmap
        return None, None

    def _add_work(self) -> None:
        if self._bgm_operation_running():
            show_message(
                self,
                "正在同步",
                "请等待当前 BGM 操作完成后再试。",
                "info",
            )
            return
        dialog = WorkEditorDialog(
            self.repository,
            default_status_code=self.current_status_code,
            parent=self,
        )
        if dialog.exec() != dialog.DialogCode.Accepted or not dialog.result_data:
            return
        data = dialog.result_data
        localize_image = dialog.localize_image_on_save
        if self._bgm_token.strip() and data.bgm_subject_id is not None:
            self._start_bgm_add_work(data, localize_image=localize_image)
            return
        self._save_new_work(data, localize_image=localize_image)

    def _save_new_work(
        self,
        data: WorkInput,
        *,
        bgm_synced: bool = False,
        localize_image: bool = False,
    ) -> None:
        try:
            subject_id = self.repository.create_work(data)
        except Exception as error:
            logger.exception("新增作品失败：name=%s", data.name)
            prefix = "BGM 已更新，但本地保存失败：" if bgm_synced else ""
            show_message(self, "保存失败", f"{prefix}{error}", "error")
            return
        self.current_status_code = data.watched_status_code
        self.current_page = 1
        self.settings.setValue("last_status", self.current_status_code)
        self.reload_data()
        if localize_image and data.image_url.strip():
            logger.info(
                "新增作品后开始本地化图片：subject_id=%s, image_url=%s",
                subject_id,
                data.image_url,
            )
            self._image_localizer.localize(
                subject_id,
                data.name,
                data.image_url,
            )
        if bgm_synced:
            show_message(
                self,
                "新增成功",
                "BGM 收藏状态已更新，本地数据已保存。",
                "info",
            )

    def _start_bgm_add_work(
        self,
        data: WorkInput,
        *,
        localize_image: bool = False,
    ) -> None:
        self.sync_bgm_button.setEnabled(False)
        self.sync_bgm_button.setText("正在更新 BGM 收藏...")
        self._pending_add_data = data
        self._pending_localize_image = localize_image
        thread = QThread(self)
        worker = _BgmAddWorkWorker(self._bgm_token, data)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(self._bgm_add_work_succeeded)
        worker.failed.connect(self._bgm_add_work_failed)
        worker.succeeded.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.succeeded.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._bgm_add_work_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._bgm_add_thread = thread
        self._bgm_add_worker = worker
        thread.start()

    def _import_from_bgm(self) -> None:
        start_directory = self._import_start_directory()
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择 BGM JSON 文件",
            start_directory,
            "JSON 文件 (*.json)",
        )
        if not files:
            return
        logger.info("选择 BGM 文件：count=%d", len(files))
        self.settings.setValue("import_directory", str(Path(files[0]).parent))

        self.import_button.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            result = BgmFolderImporter(self.repository).import_files(files)
        except Exception as error:
            logger.exception("导入 BGM 文件失败")
            show_message(self, "导入失败", str(error), "error")
            return
        finally:
            QApplication.restoreOverrideCursor()
            self.import_button.setEnabled(True)

        self._apply_sort_order("desc")
        self.current_page = 1
        self.reload_data()
        details = (
            f"读取文件：{result.files_read} 个\n"
            f"新增作品：{result.inserted} 部\n"
            f"重复记录已拒绝：{result.skipped} 部\n"
            f"忽略无效记录：{result.invalid} 条"
        )
        if result.errors:
            details += "\n\n文件错误：\n" + "\n".join(result.errors[:5])
        show_message(self, "导入完成", details, "info")

    def _import_start_directory(self) -> str:
        saved = str(self.settings.value("import_directory", "") or "")
        if saved and Path(saved).is_dir():
            return saved
        documents = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        if documents and Path(documents).is_dir():
            return documents
        return str(Path.home())

    def _save_bgm_username(self) -> str:
        username = self.bgm_username_edit.text().strip()
        if not username:
            show_message(
                self,
                "缺少 BGM 用户名",
                "请先输入 BGM 用户名或 UID。",
                "warning",
            )
            self.bgm_username_edit.setFocus()
            return ""
        self.settings.setValue("bgm_username", username)
        self._set_bgm_account_editing(False)
        return username

    def _set_bgm_account_editing(self, editing: bool, *, focus: bool = True) -> None:
        self.account_edit_host.setVisible(editing)
        self.account_bound_host.setVisible(not editing)
        if editing:
            if focus:
                self.bgm_username_edit.setFocus()
                self.bgm_username_edit.selectAll()
            return
        username = self.bgm_username_edit.text().strip()
        self.bound_account_label.setText(f"已绑定：{username}")
        self.bound_account_label.setToolTip(username)

    def _bind_bgm_username(self) -> None:
        username = self._save_bgm_username()
        if not username:
            return
        logger.info("绑定 BGM 用户名/UID：%s", username)
        show_message(self, "绑定成功", "下次启动时会自动读取。", "info")

    def _selected_online_status_codes(self) -> list[int]:
        return sorted(
            code
            for code, action in self.online_status_actions.items()
            if action.isChecked()
        )

    def _update_online_scope(self) -> None:
        selected = self._selected_online_status_codes()
        status_count = sum(1 for code in WATCHED_STATUSES if code > 0)
        if len(selected) == status_count:
            text = "同步状态：全部"
        elif not selected:
            text = "同步状态：未选择"
        elif len(selected) == 1:
            text = f"同步状态：{WATCHED_STATUSES[selected[0]]}"
        else:
            text = f"同步状态：已选 {len(selected)} 种"
        self.online_scope_button.setText(text)
        if hasattr(self, "online_import_button"):
            self.online_import_button.setEnabled(bool(selected))

    def _start_online_import(self) -> None:
        if self._bgm_operation_running():
            show_message(
                self,
                "正在同步",
                "请等待当前 BGM 操作完成后再试。",
                "info",
            )
            return
        selected_types = self._selected_online_status_codes()
        if not selected_types:
            show_message(
                self,
                "未选择同步状态",
                "请至少选择一种观看状态。",
                "warning",
            )
            return
        username = self._save_bgm_username()
        if not username:
            return

        logger.info("开始在线同步 BGM 收藏：username=%s", username)
        self.online_import_button.setEnabled(False)
        self.online_import_button.setText("正在在线同步...")
        self.online_scope_button.setEnabled(False)
        self.import_button.setEnabled(False)
        thread = QThread(self)
        worker = _BgmCollectionImportWorker(username, selected_types)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(self._online_import_succeeded)
        worker.failed.connect(self._online_import_failed)
        worker.succeeded.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.succeeded.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._online_import_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._bgm_import_thread = thread
        self._bgm_import_worker = worker
        thread.start()

    @Slot(object)
    def _online_import_succeeded(self, collections: object) -> None:
        try:
            result = BgmFolderImporter(self.repository).import_collections(
                collections
            )
        except Exception as error:
            logger.exception("在线收藏写入本地数据库失败")
            show_message(self, "在线同步失败", str(error), "error")
            return

        self._apply_sort_order("desc")
        self.current_page = 1
        self.reload_data()
        total = sum(len(records) for records in collections.values())
        status_text = "、".join(
            WATCHED_STATUSES[code] for code in sorted(collections)
        )
        details = (
            f"同步范围：{status_text}\n"
            f"在线读取：{total} 条\n"
            f"新增作品：{result.inserted} 部\n"
            f"重复记录已拒绝：{result.skipped} 部\n"
            f"忽略无效记录：{result.invalid} 条"
        )
        show_message(self, "在线同步完成", details, "info")

    @Slot(str)
    def _online_import_failed(self, message: str) -> None:
        show_message(self, "在线同步失败", message, "error")

    @Slot()
    def _online_import_thread_finished(self) -> None:
        self._bgm_import_thread = None
        self._bgm_import_worker = None
        self.online_scope_button.setEnabled(True)
        self._update_online_scope()
        self.online_import_button.setText("从 BGM 在线同步")
        self.import_button.setEnabled(True)

    def _clean_unmarked_subjects(self) -> None:
        if self._bgm_operation_running():
            show_message(
                self,
                "正在同步",
                "请等待当前 BGM 操作完成后再试。",
                "info",
            )
            return
        dialog = UnmarkedCleanupDialog(self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        months = dialog.months
        try:
            deleted = self.repository.delete_unmarked_subjects(months)
        except Exception as error:
            logger.exception("清理未标记作品失败：months=%d", months)
            show_message(self, "清理失败", str(error), "error")
            return

        self._season_page = 1
        self.reload_season_data()
        self._refresh_navigation()
        show_message(
            self,
            "清理完成",
            f"清理条件：{months} 个月前及以上\n"
            f"已删除作品：{deleted} 部",
            "info",
        )

    def _pull_season_anime(self) -> None:
        if self._bgm_operation_running():
            show_message(
                self,
                "正在同步",
                "请等待当前 BGM 操作完成后再试。",
                "info",
            )
            return

        dialog = SeasonMonthDialog(self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return

        year = dialog.selected_year
        month = dialog.selected_month
        self._pending_season_year = year
        self._pending_season_month = month

        logger.info(
            "开始拉取 BGM 当季新番：year=%d, month=%d",
            year,
            month,
        )
        self.season_pull_button.setEnabled(False)
        self.season_pull_button.setText("正在拉取当季新番...")
        self.season_header_pull_button.setEnabled(False)
        self.season_header_pull_button.setText("正在拉取当月新番...")
        thread = QThread(self)
        worker = _BgmSeasonFetchWorker(year, month)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(self._season_fetch_succeeded)
        worker.failed.connect(self._season_fetch_failed)
        worker.succeeded.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.succeeded.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._season_fetch_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._bgm_season_thread = thread
        self._bgm_season_worker = worker
        thread.start()

    @Slot(object)
    def _season_fetch_succeeded(self, records: object) -> None:
        year = self._pending_season_year
        month = self._pending_season_month
        try:
            result = BgmSeasonImporter(self.repository).import_subjects(
                records
            )
        except Exception as error:
            logger.exception("当季新番写入本地数据库失败")
            show_message(self, "同步失败", str(error), "error")
            return

        self._season_page = 1
        self.reload_season_data()
        self._refresh_navigation()
        details = (
            f"同步月份：{year:04d}-{month:02d}\n"
            f"接口读取：{result.fetched} 部\n"
            f"新增当季作品：{result.inserted} 部\n"
            f"已存在跳过：{result.skipped} 部\n"
            f"忽略无效：{result.invalid} 条"
        )
        kind = "warning" if result.invalid else "info"
        show_message(self, "当季新番同步完成", details, kind)

    @Slot(str)
    def _season_fetch_failed(self, message: str) -> None:
        show_message(self, "当季新番同步失败", message, "error")

    @Slot()
    def _season_fetch_thread_finished(self) -> None:
        self._bgm_season_thread = None
        self._bgm_season_worker = None
        self._pending_season_year = 0
        self._pending_season_month = 0
        self.season_pull_button.setEnabled(True)
        self.season_pull_button.setText("从bgm拉取当季新番")
        self.season_header_pull_button.setEnabled(True)
        self.season_header_pull_button.setText("从bgm拉取当月新番")

    def _start_bgm_sync(self) -> None:
        if self._bgm_operation_running():
            return
        if not self._bgm_token.strip():
            logger.warning("未提供 BGM Token，取消同步收看记录")
            show_message(
                self,
                "无法同步",
                "未提供 BGM Token。请使用 --bgm-token <token> 参数启动程序。",
                "warning",
            )
            return

        candidates = self.repository.list_bgm_sync_candidates(3)
        if not candidates:
            logger.warning("没有“在看”作品，取消同步收看记录")
            show_message(
                self,
                "无法同步",
                "当前没有“在看”作品可以同步。",
                "info",
            )
            return

        logger.info("开始同步收看记录至 BGM：subjects=%d", len(candidates))
        self.sync_bgm_button.setEnabled(False)
        self.sync_bgm_button.setText("正在同步...")
        thread = QThread(self)
        worker = _BgmEpisodeSyncWorker(self._bgm_token, candidates)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(self._bgm_sync_succeeded)
        worker.failed.connect(self._bgm_sync_failed)
        worker.succeeded.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.succeeded.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._bgm_sync_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._bgm_sync_thread = thread
        self._bgm_sync_worker = worker
        thread.start()

    @Slot(object)
    def _bgm_sync_succeeded(self, result: EpisodeSyncResult) -> None:
        details = (
            f"在看作品：{result.total} 部\n"
            f"已更新：{result.synced_subjects} 部\n"
            f"无需更新：{result.already_synced} 部\n"
            f"无观看进度：{result.skipped_no_progress} 部\n"
            f"同步失败：{result.failed} 部\n"
            f"本次标记看过：{result.episodes_marked} 集"
        )
        if result.errors:
            details += "\n\n失败详情：\n" + "\n".join(result.errors[:5])
        kind = "warning" if result.failed else "info"
        show_message(self, "同步完成", details, kind)

    @Slot(str)
    def _bgm_sync_failed(self, message: str) -> None:
        show_message(self, "同步失败", message, "error")

    @Slot()
    def _bgm_sync_thread_finished(self) -> None:
        self._bgm_sync_thread = None
        self._bgm_sync_worker = None
        self.sync_bgm_button.setEnabled(True)
        self.sync_bgm_button.setText("同步收看记录至 BGM")

    @Slot(object)
    def _bgm_watched_succeeded(self, result: object) -> None:
        subject_id, rate, comment, episodes_marked = result
        self._set_card_completing(subject_id, False)
        try:
            self.repository.complete_work(
                subject_id, rate=rate, comment=comment
            )
        except Exception as error:
            logger.exception("BGM 更新成功后，本地标记看过失败")
            show_message(
                self,
                "本地保存失败",
                f"BGM 已更新，但本地保存失败：{error}",
                "error",
            )
            return
        self._watched_result_drafts.pop(subject_id, None)
        self.reload_data(preserve_scroll=True)
        show_message(
            self,
            "已标记为看过",
            f"BGM 和本地数据已更新，本次标记 {episodes_marked} 个章节。",
            "info",
        )

    @Slot(str)
    def _bgm_watched_failed(self, message: str) -> None:
        if self._active_watched_subject_id is not None:
            self._set_card_completing(
                self._active_watched_subject_id, False
            )
        show_message(self, "标记看过失败", message, "error")

    @Slot()
    def _bgm_watched_thread_finished(self) -> None:
        self._bgm_watched_thread = None
        self._bgm_watched_worker = None
        for subject_id in list(self._completing_subject_ids):
            self._set_card_completing(subject_id, False)
        self._active_watched_subject_id = None
        self.sync_bgm_button.setEnabled(True)
        self.sync_bgm_button.setText("同步收看记录至 BGM")

    @Slot()
    def _bgm_add_work_succeeded(self) -> None:
        data = self._pending_add_data
        if data is None:
            return
        self._save_new_work(
            data,
            bgm_synced=True,
            localize_image=self._pending_localize_image,
        )

    @Slot(str)
    def _bgm_add_work_failed(self, message: str) -> None:
        show_message(
            self,
            "新增失败",
            f"{message}\nBGM 收藏状态未更新成功，本地数据未保存。",
            "error",
        )

    @Slot()
    def _bgm_add_work_thread_finished(self) -> None:
        self._bgm_add_thread = None
        self._bgm_add_worker = None
        self._pending_add_data = None
        self._pending_localize_image = False
        self.sync_bgm_button.setEnabled(True)
        self.sync_bgm_button.setText("同步收看记录至 BGM")

    @Slot("qint64", str, str)
    def _image_localization_succeeded(
        self,
        subject_id: int,
        image_url: str,
        image_url_local: str,
    ) -> None:
        try:
            updated = self.repository.update_subject_image_localization(
                subject_id,
                image_url,
                image_url_local,
            )
        except Exception:
            logger.exception(
                "保存新增作品本地图片路径失败：subject_id=%s",
                subject_id,
            )
            return
        if updated:
            self.reload_data(preserve_scroll=True)

    @Slot("qint64", str, str)
    def _image_localization_failed(
        self,
        subject_id: int,
        image_url: str,
        message: str,
    ) -> None:
        del subject_id, image_url
        show_message(
            self,
            "图片本地化失败",
            f"作品已保存，但图片本地化失败：{message}",
            "warning",
        )

    def _set_card_completing(
        self, subject_id: int, completing: bool
    ) -> None:
        if completing:
            self._completing_subject_ids.add(subject_id)
        else:
            self._completing_subject_ids.discard(subject_id)
        for card in self.grid_host.findChildren(AnimeCard):
            if card.item.subject_id == subject_id:
                card.set_completing(completing)

    def _bgm_operation_running(self) -> bool:
        return any(
            thread is not None and thread.isRunning()
            for thread in (
                self._bgm_sync_thread,
                self._bgm_watched_thread,
                self._bgm_import_thread,
                self._bgm_season_thread,
                self._bgm_add_thread,
            )
        )

    def closeEvent(self, event: object) -> None:
        if self._bgm_operation_running():
            show_message(
                self,
                "正在同步",
                "BGM 操作仍在进行，请等待完成后再关闭程序。",
                "info",
            )
            event.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("page_size", self.page_size)
        self.settings.setValue("last_status", self.current_status_code)
        super().closeEvent(event)

    def showEvent(self, event: object) -> None:
        super().showEvent(event)
        if not self._rounded_window_enabled:
            self._rounded_window_enabled = True
            enable_rounded_window(self)
