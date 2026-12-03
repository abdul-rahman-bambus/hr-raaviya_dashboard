/** @odoo-module **/

import { Many2OneAvatarUserField, many2OneAvatarUserField } from "@mail/views/web/fields/many2one_avatar_user_field/many2one_avatar_user_field";
import { registry } from "@web/core/registry";
import { imageUrl } from "@web/core/utils/urls";

class PunchLogEmployeeThumbnail extends Many2OneAvatarUserField {
    static template = "bambus_hr_daily_ops.PunchLogEmployeeThumbnail";

    get thumbnailUrl() {
        const { record, name } = this.props;
        return imageUrl(this.relation, record.data[name][0], "image_128", {
            unique: record.data.bambus_employee_profile_write_date,
        });
    }
}

registry.category("fields").add("bambus_punch_log_employee_thumbnail", {
    ...many2OneAvatarUserField,
    component: PunchLogEmployeeThumbnail,
});
