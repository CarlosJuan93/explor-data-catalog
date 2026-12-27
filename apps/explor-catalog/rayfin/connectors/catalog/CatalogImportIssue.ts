import { entity, role, text } from '@microsoft/rayfin-core';
import { Source } from '@microsoft/rayfin-connectors';

// Written by the refresh notebook: one row per YAML file with status ok, warning, skipped or error.
@role('authenticated', ['read'])
@entity()
export class CatalogImportIssue extends Source({ schema: 'dbo', table: 'catalog_import_report', primaryKey: [] }) {
  @text({ optional: true }) path?: string;
  @text({ optional: true }) status?: string;
  @text({ optional: true }) message?: string;
  @text({ optional: true }) revision?: string;
  @text({ optional: true, column: 'run_at' }) runAt?: string;
}
