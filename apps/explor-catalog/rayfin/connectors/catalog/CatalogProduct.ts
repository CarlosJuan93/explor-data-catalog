import { entity, role, text } from '@microsoft/rayfin-core';
import { Source } from '@microsoft/rayfin-connectors';

@role('authenticated', ['read'])
@entity()
export class CatalogProduct extends Source({ schema: 'dbo', table: 'catalog_products', primaryKey: [] }) {
  @text({ optional: true }) id?: string;
  @text({ optional: true }) name?: string;
  @text({ optional: true }) domain?: string;
  @text({ optional: true }) status?: string;
  @text({ optional: true }) owner?: string;
  @text({ optional: true, column: 'product_json' }) productJson?: string;
  @text({ optional: true, column: 'source_provider' }) sourceProvider?: string;
  @text({ optional: true }) repository?: string;
  @text({ optional: true }) branch?: string;
  @text({ optional: true }) revision?: string;
  @text({ optional: true, column: 'generated_at' }) generatedAt?: string;
}
