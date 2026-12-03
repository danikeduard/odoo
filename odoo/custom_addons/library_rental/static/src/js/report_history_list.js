import { registry } from "@web/core/registry";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

class LibraryReportHistoryListController extends ListController {
    openRecord(record) {
        const filename = record.data.pdf_filename || "report.pdf";
        window.open(
            `/web/content/library.report.history/${record.resId}/pdf_file/${filename}`,
            "_blank"
        );
    }
}

registry.category("views").add("library_report_history_list", {
    ...listView,
    Controller: LibraryReportHistoryListController,
});
