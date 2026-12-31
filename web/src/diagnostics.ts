import type { Translate } from "./i18n";
import type { MessageKey } from "./messages";

// The web API also serves CLI-backed operations and sends their original diagnostics.
const exactMessages: Readonly<Record<string, MessageKey | undefined>> = {
  "Open the local Cookbook app to make changes.": "localAppRequired",
  "The workspace is busy. Try again in a moment.": "workspaceBusy",
  "Check the supplied fields.": "checkFields",
  "Field required": "requiredField",
  "unrecognized ISO 3166-1 country": "unknownCountry",
  "unrecognized BCP 47 language tag": "unknownRecipeLanguage",
  "quantity minimum exceeds maximum": "quantityOrder",
  "This recipe changed on disk. Reload it before saving.": "recipeChanged",
  "This cookbook changed on disk. Reload it before saving.": "cookbookChanged",
  "This library changed on disk. Reload it before saving.": "libraryChanged",
  "The card design changed. Reload the saved recipe before saving the design.": "cardDesignChanged",
  "The course colors changed. Reload them before saving.": "courseColorsChanged",
  "Enter a library name that can be used as a Windows folder name.": "invalidLibraryName",
  "All recipes is the name of the workspace catalog.": "reservedLibraryName",
  "The destination library folder is unavailable.": "destinationMissing",
  "review the saved recipe before publication": "reviewBeforePublishing",
  "save changed content for review before publication": "saveReviewBeforePublishing",
  "the classic template requires a photo for publication": "publishNeedsPhoto",
  "Choose at least one recipe for the new cookbook.": "chooseOneRecipe",
  "Add at least one recipe before previewing or printing this cookbook.": "emptyBookPreview",
  "Enter all four crop coordinates.": "cropIncomplete",
  "crop box must lie inside the oriented original": "cropOutsidePhoto",
  "photo is too small for a 2:3 portrait": "photoTooSmall",
  "Choose a still photo for upload.": "stillPhotoRequired",
  "Choose a country for the flag.": "chooseFlagCountry",
  "This region cannot be matched to a flag name.": "invalidFlagRegion",
  "This icon changed. Reopen it before replacing it.": "iconChanged",
  "Choose either a photo resolution or a custom PPI.": "invalidPrintResolution",
  "photo height must be at least 3 pixels": "printPhotoTooSmall",
  "Add a photo with a print portrait to export a standalone card.": "previewNeedsPortrait",
  "An export is already running. Wait for it to finish.": "exportBusy",
  "This export is outside the current app session.": "exportSession",
  "The PDF is available when the export finishes.": "exportPending",
  "The exported PDF was moved or removed.": "pdfMissing",
  "PDF export failed. See the server log for details.": "serverLogError",
};

const templates: readonly (readonly [RegExp, MessageKey])[] = [
  [/^The request failed \((?<status>\d+)\)\.$/, "requestFailed"],
  [/^The (?:file|request) exceeds the (?<limit>[\d,]+)-byte limit\.$/, "fileTooLarge"],
  [/^recipe (?<id>[a-f\d-]+) not found$/, "recipeNotFound"],
  [/^cookbook (?<id>[a-f\d-]+) not found$/, "cookbookNotFound"],
  [/^library (?<id>[a-f\d-]+) not found$/, "libraryNotFound"],
  [/^A recipe named (?<name>.+) already exists\. Choose a different name\.$/, "duplicateRecipe"],
  [/^A cookbook named (?<name>.+) already exists\. Choose a different name\.$/, "duplicateCookbook"],
  [/^A library named (?<name>.+) already exists\.$/, "duplicateLibrary"],
  [/^Remove missing recipe references before saving: (?<ids>.+)$/, "missingRecipeReferences"],
  [/^Invalid recipe JSON: /, "invalidRecipeJson"],
  [/^Cookbook sheet (?<sheet>\d+) is outside this selection\.$/, "sheetOutOfRange"],
  [/^invalid or unreadable image: /, "invalidImage"],
  [/^unsupported image format \(use (?<formats>[^)]+)\): /, "unsupportedImageFormat"],
  [/^image exceeds the (?<pixels>[\d,]+)-pixel limit: /, "imagePixelLimit"],
  [/^image exceeds the (?<limit>[\d,]+)-byte limit: /, "fileTooLarge"],
  [/^A different flag is registered for (?<place>.+)\.$/, "duplicateFlag"],
  [/^unresolved asset: (?<id>.+)$/, "missingAsset"],
  [/^unavailable recipe icon: (?<id>.+)$/, "missingIcon"],
  [/^missing asset file: (?<path>.+)$/, "missingAssetFile"],
  [/^asset bytes or dimensions changed: (?<path>.+)$/, "assetFileChanged"],
  [/^missing (?<profile>\S+) derivative for (?<id>.+)$/, "missingDerivative"],
  [/^(?<id>.+): portrait must be 2:3$/, "portraitRatio"],
  [/^(?<name>.+): select and optimize a photo before printing$/s, "photoNeedsPortrait"],
  [/\bis a required property\b/, "requiredField"],
  [/\bis too short$|^String should have at least 1 character$/, "requiredField"],
  [/^Input should be |\bis not valid under any of the given schemas$|\bdoes not match ['"]/, "invalidValue"],
];

export function translateDiagnostic(t: Translate, message: string): string | undefined {
  const reason = message.replace(/^Value error, /, "");
  const exact = Object.hasOwn(exactMessages, reason) ? exactMessages[reason] : undefined;
  if (exact) return t(exact);
  for (const [pattern, key] of templates) {
    const match = pattern.exec(reason);
    if (match) return t(key, match.groups);
  }
}
