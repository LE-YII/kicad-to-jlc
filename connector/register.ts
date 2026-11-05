// Copy migration-redraw.ts to easyeda-agent/extension/src/.
// Merge these handlers into extension/src/actions.ts's HANDLERS table.
import * as migration from './migration-redraw';
export const migrationHandlers = {
 'project.migration.create': migration.createNativeProject,
 'pcb.migration.new_board': migration.newNativeBoard,
 'library.migration.footprint': migration.redrawFootprint,
 'pcb.migration.place': migration.placeNative,
 'pcb.migration.draw': migration.drawNative,
 'pcb.migration.inspect': migration.inspectNative,
 'project.migration.source': migration.readSource,
};

// Also add the same typed actions to internal/protocol/actions.go:
// create: DomainProject, Mutates=true
// new_board/place/draw: DomainPcb, Mutates=true
// footprint: DomainLibrary, Mutates=true
// inspect: DomainPcb, read-only
// source: DomainDocument, read-only
// All require NeedsWindow=true. Preserve the upstream registration conventions.
// Then rebuild/install the CLI, daemon and connector as a matching version set.
