const library = "components/reading/library/";
const reader = "components/reading/workspace/";
export const readingTopicDetails = {
  ...Object.fromEntries(["zh", "en"].map(language => [
    `locales/${language}/app.json`, [
      ['  "reading.selectForTopic":', `  "reading.addSelection": "${language === "zh" ? "将所选资料加入专题" : "Add selected materials to topic"}",
  "reading.topicChat": "${language === "zh" ? "专题对话" : "Topic discussion"}",
  "reading.documentChat": "${language === "zh" ? "单篇对话" : "Document chat"}",
  "reading.askTopic": "${language === "zh" ? "针对专题中的资料提问…" : "Ask about the materials in this topic…"}",
  "reading.selectForTopic":`],
    ],
  ])),
  [`${reader}ReadingCompanion.tsx`]: [
    ['import { ReadingHistory }', 'import { isDocumentReader } from "@/leornian/reading-library";\nimport { ReadingHistory }'],
    ['activeConversation?.title?.trim() || t("Reading companion title")',
      'activeConversation?.title?.trim() || t(isDocumentReader(workspaceId) ? "reading.documentChat" : "reading.topicChat")'],
    ['placeholder={askHint || t("Ask about this material…")}',
      'placeholder={askHint || t(isDocumentReader(workspaceId) ? "Ask about this material…" : "reading.askTopic")}'],
  ],
  [`${library}ReadingLibrary.tsx`]: [
    ['import { FolderDialog }', 'import { AddMaterialsDialog } from "./AddMaterialsDialog";\nimport { FolderDialog }'],
    [/      \{folderDialog && \(\n        <FolderDialog key="folder"[\s\S]*?      \)\}/, `      {folderDialog?.mode === "create" && <AddMaterialsDialog key="create" mode="create"
        onClose={() => setFolderDialog(null)}
        onDone={({ workspace }) => {
          if (workspace) router.push(readingCollectionRoute(workspace.workspace_id));
        }} />}
      {folderDialog?.mode === "edit" && <FolderDialog key="folder" collection={folderDialog.collection}
        onClose={() => setFolderDialog(null)}
        onSaved={async () => { setFolderDialog(null); await refresh(); }} />}`],
    ['          material.status === "processing" ||\n          material.status === "queued" ||\n          material.status === "failed"',
      '          !!material.collections?.length && ["processing", "queued", "failed"].includes(material.status)'],
  ],
  [`${library}MaterialLibrary.tsx`]: [
    ['              onAssign={() => {\n                setMenuFor(null);', `              onAssign={() => {
                endSelection();
                setMenuFor(null);`],
    ["  const resultsMotion =", `  useEffect(() => {
    if (!tally.processing) return;
    const timer = window.setTimeout(() => void refresh(), 4000);
    return () => window.clearTimeout(timer);
  }, [tally, refresh]);

  const resultsMotion =`],
  ],
  [`${library}AddMaterialsDialog.tsx`]: [
    ['        if (mode === "upload") {', `        if (items.length) {
          setItems(current => [...current, { key: \`url:\${url}:\${current.length}\`, kind: "url", url, label: url, decision: "reuse" }]);
          return;
        }
        if (mode === "upload") {`],
    ["[mode, onDone, t, title, workspaceId, working]", "[items.length, mode, onDone, t, title, workspaceId, working]"],
    ['          <button\n            type="button"\n            aria-expanded={showPicker}', '          {mode !== "upload" && <><button\n            type="button"\n            aria-expanded={showPicker}'],
    ['            <LibraryPicker onPick={pickLibrary} selectedIds={selectedLibraryIds} />\n          </Expand>',
      '            <LibraryPicker onPick={pickLibrary} selectedIds={selectedLibraryIds} />\n          </Expand></>}'],
  ],
};
const libraryImport = [
  'import { learningLibrary, libraryItemKey } from "@/lib/learning-library";',
  'import { libraryItemKey } from "@/lib/learning-library";\nimport { readingLibrary } from "@/leornian/reading-library";',
];

const copy = {
  "reading.selectForTopic": ["多选", "Select materials"],
  "reading.selectionCount": ["已选 {{count}} 份", "{{count}} selected"],
  "reading.readTopic": ["联合阅读", "Read together"],
  "reading.single": ["单独阅读", "Read separately"],
  "reading.uploadAndOpen": ["上传并阅读", "Upload and read"],
  "reading.openFailed": ["无法打开这份资料，请稍后重试。", "Could not open this material."],
  "reading.topicDescription": ["选择多份资料，在同一段对话里对比内容、归纳观点。", "Compare and discuss multiple materials in one conversation."],
  "Material library": ["全部资料", "All materials"],
  "Collections": ["阅读专题", "Reading topics"],
  "New collection": ["新建专题", "New topic"],
  "New collection…": ["新建专题…", "New topic…"],
  "In collections": ["所属专题", "Topics"],
  "Not in a collection": ["未加入专题", "No topic"],
  "Add to a collection": ["加入专题", "Add to topic"],
  "All collections": ["全部专题", "All topics"],
  "Collection": ["阅读专题", "Topic"],
  "Collection name": ["专题名称", "Topic name"],
  "Remove from collection": ["从专题移除", "Remove from topic"],
  "No collections yet": ["还没有阅读专题", "No reading topics yet"],
  "Search collections and materials": ["搜索专题或其中的资料", "Search topics and materials"],
  "Opening collection…": ["正在打开阅读器…", "Opening reader…"],
  "This collection could not be opened.": ["无法打开阅读器。", "Could not open the reader."],
  "Put PDFs, web pages and lectures into one collection and read them with an AI companion that can always point back to the source.":
    ["点击资料直接阅读和提问。想对比多份资料时，选择「多选」加入专题。", "Open a material to read and ask questions. Select several to compare them in a topic."],
  "A collection is one reading task: a paper with its survey, every lecture of a course, a few chapters of a book. Everything in it shares the same conversations and annotations.":
    ["从全部资料中选择几份相关的内容，一起阅读和提问。专题对话单独保存，原文批注和阅读进度随资料保留。", "Choose related materials to discuss together. Topics keep separate conversations; annotations and progress stay with each material."],
  "Uploaded material stays in your library until you put it in a collection.":
    ["上传一份后直接开始阅读。批量上传的资料会保存在「全部资料」中。", "A single upload opens immediately. Batch uploads stay in All materials."],
  "A collection holds several materials you read and discuss together.":
    ["从已有资料中选择，或添加新文件和链接。专题对话独立保存。", "Choose existing materials or add files and links. Discussions stay in this topic."],
  "Files, links and materials already in your library.": ["添加文件、链接，或从全部资料中选择。", "Add files, links or existing materials."],
  "Remove “{{title}}” from this collection? It stays in your library.":
    ["从专题移除《{{title}}》？原资料、进度和批注都会保留。", "Remove “{{title}}” from this topic? The material, progress and annotations are kept."],
};

function readingCopy(language) {
  return [[/^\{[\s\S]*\}\s*$/, source => {
    const catalog = JSON.parse(source);
    for (const [key, value] of Object.entries(catalog)) {
      if (typeof value !== "string") continue;
      if (language === "zh" && value.includes("资料组")) catalog[key] = value.replaceAll("资料组", "专题");
      if (language === "en" && /^(?:Collection menu|Delete collection|Back to collections|Rename collection|Collection actions|Edit collection|Untitled collection|Materials in this collection|Could not open this collection\.|Could not load your collections\.|You have no collections yet\.|It is already in every collection you have\.|\{\{count\}\} collections_\w+)$/.test(key)) {
        catalog[key] = value.replaceAll("collection", "topic").replaceAll("Collection", "Topic");
      }
    }
    for (const [key, labels] of Object.entries(copy)) catalog[key] = labels[language === "zh" ? 0 : 1];
    return JSON.stringify(catalog, null, 2) + "\n";
  }]];
}

export const readingTopicPatches = {
  "locales/zh/app.json": readingCopy("zh"),
  "locales/en/app.json": readingCopy("en"),
  "lib/learning-routes.ts": [
    ["export const READING_MATERIALS =", "export const READING_TOPICS = `${READING_HOME}/topics`\nexport const READING_MATERIALS ="],
  ],
  "app/(workspace)/learning/reading/page.tsx": [
    ['import { ReadingLibraryPage } from "@/components/reading/library/ReadingLibrary";',
      'import { MaterialLibraryPage } from "@/components/reading/library/MaterialLibrary";'],
    ["<ReadingLibraryPage />", "<MaterialLibraryPage />"],
  ],
  "lib/reading-workspace-api.ts": [
    ["export async function listReadingLibraryMaterials(", `export async function openReadingDocument(materialId: string, scope = activeWorkspaceId()) {
  const result = await json<{ workspace_id: string }>(
    scopedUrl(\`/materials/\${encodeURIComponent(materialId)}/open\`, scope), { method: "POST" },
  );
  return result.workspace_id;
}

export async function importLibraryLinks(urls: string[]) {
  const result = await json<{ material_ids: string[] }>("/library/links", {
    method: "POST", body: JSON.stringify({ urls }),
  });
  return result.material_ids;
}

export async function listReadingLibraryMaterials(`],
    ["  makeActive = false,\n", "  makeActive = false,\n  scope = activeWorkspaceId(),\n"],
    ["    `/workspaces/${workspaceId}/materials`,", "    scopedUrl(`/workspaces/${workspaceId}/materials`, scope),"],
  ],
  [`${library}LibraryShell.tsx`]: [
    ["READING_HOME, READING_MATERIALS", "READING_HOME, READING_TOPICS"],
    ["subtitle={t(", `subtitle={view === 'collections' ? t('reading.topicDescription') : t(`],
    [/          <ViewTab\n            href=\{scopedUrl\(READING_HOME\)\}[\s\S]*?          \/>\n          <ViewTab[\s\S]*?          \/>/,
      `          <ViewTab href={scopedUrl(READING_HOME)} label={t('Material library')}
            count={materials} active={view === 'materials'} />
          <ViewTab href={scopedUrl(READING_TOPICS)} label={t('Collections')}
            count={collections} active={view === 'collections'} />`],
  ],
  [`${library}ReadingLibrary.tsx`]: [
    libraryImport,
    [/      const \[collectionRows, library\] = await Promise\.all\([\s\S]*?      setMaterials\(library.items\);/,
      `      const result = await readingLibrary();
      setCollections(result.topics);
      setMaterials(result.materials);`],
    ["  }, [search, t]);", "  }, [t]);"],
    ["    const sorted = [...collections];", `    const query = search.trim().toLowerCase();
    const sorted = collections.filter(row => !query ||
      [row.title, row.description, ...row.tabs.flatMap(tab => [tab.material.title, tab.material.filename])]
        .some(value => value?.toLowerCase().includes(query)));`],
    ["[collections, i18n.language, sort]", "[collections, i18n.language, sort, search]"],
    ["collectionCount={rows.length}", "collectionCount={collections.length}"],
    ['{t("Start reading")}', '{t("reading.readTopic")}'],
  ],
  [`${library}MaterialLibrary.tsx`]: [
    libraryImport,
    ["  addReadingWorkspaceMaterial,", `  openReadingDocument,
  addReadingWorkspaceMaterial,`],
    ['import { LibraryShell }', `import { materialKey, missingMaterials } from "@/leornian/reading-library";
import { TopicSelection } from "@/leornian/TopicSelection";
import { LibraryShell }`],
    [/  const \[assignFor, setAssignFor\][\s\S]*?\n  \);/, `  const [assignFor, setAssignFor] = useState<ReadingLibraryMaterial[] | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [checked, setChecked] = useState<string[]>([]);
  const selected = materials.filter(row => checked.includes(materialKey(row)));
  const endSelection = () => { setSelecting(false); setChecked([]); };
  const [opening, setOpening] = useState("");
  const openDocument = async (id: string, scope?: string) => {
    if (opening) return;
    setOpening(id);
    setError("");
    try {
      const reader = await openReadingDocument(id, scope);
      router.push(readingCollectionRoute(reader, scope));
    } catch {
      setError(t("reading.openFailed"));
    } finally {
      setOpening("");
    }
  };`],
    [/      const \[library, collectionRows\] = await Promise\.all\([\s\S]*?      setCollections\(collectionRows.items\);/,
      `      const library = await readingLibrary();
      setMaterials(library.materials);
      setCounts(null);
      setCollections(library.topics);`],
    ["setAssignFor(library.items.find(row => row.material_id === requested) ?? null);",
      "const found = library.materials.find(row => row.material_id === requested);\n        setAssignFor(found ? [found] : null);"],
    ["`${row.title} ${row.filename}`", "`${row.title} ${row.filename} ${row.source_url}`"],
    ['<div className="flex items-center gap-2 sm:ml-auto">', `<div className="flex flex-wrap items-center gap-2 sm:ml-auto">
          {!!materials.length && <TopicSelection selecting={selecting} count={selected.length}
            onSelect={() => setSelecting(true)} onCancel={endSelection} onAssign={() => setAssignFor(selected)} />}`],
    ['              locale={i18n.language}', `              locale={i18n.language}
              selecting={selecting}
              checked={checked.includes(materialKey(material))}
              opening={opening === material.material_id}
              open={() => {
                if (!selecting) return void openDocument(material.material_id, material.content_workspace_id);
                const key = materialKey(material);
                setChecked(keys => keys.includes(key) ? keys.filter(item => item !== key) : [...keys, key]);
              }}`],
    ["setAssignFor(material);", "setAssignFor([material]);"],
    ["onDone={() => {\n            setShowUpload(false);\n            void refresh();", `onDone={({ materialIds }) => {
            setShowUpload(false);
            void refresh();
            if (materialIds?.length === 1) void openDocument(materialIds[0]);`],
    ["          material={assignFor}", "          selection={assignFor}"],
    ["            setAssignFor(null);\n            await refresh();", "            setAssignFor(null);\n            endSelection();\n            await refresh();"],
    ["function MaterialRow({", "function MaterialRow({\n  selecting, checked, opening, open,"],
    ["  locale: string;", "  locale: string;\n  selecting: boolean; checked: boolean; opening: boolean; open: () => void;"],
    ["  const router = useRouter();\n  const collections = material.collections", "  const collections = material.collections"],
    [/  const open = \(\) => \{\n    const target = collections\[0\];[\s\S]*?  \};\n/, ""],
    ['          aria-label={material.title}', `          role={selecting ? "checkbox" : undefined}
          aria-checked={selecting ? checked : undefined}
          aria-label={material.title}`],
    ['          {preparing ? (', `          {selecting ? (
            <span aria-hidden className={\`grid size-4 place-items-center rounded border text-xs \${checked ? "bg-primary text-primary-foreground" : "border-current"}\`}>{checked ? "✓" : ""}</span>
          ) : opening || preparing ? (`],
    ['<button type="button" onClick={open} className=', '<button type="button" onClick={open} aria-busy={opening || undefined} aria-pressed={selecting ? checked : undefined} className='],
    ["function AssignDialog({\n  material,", "function AssignDialog({\n  selection,"],
    ["  material: ReadingLibraryMaterial;\n  collections: ReadingWorkspace[];", "  selection: ReadingLibraryMaterial[];\n  collections: ReadingWorkspace[];"],
    [/  const held = new Set\([\s\S]*?\n  if \(creating\) \{[\s\S]*?\n  \}\n\n  return \(/, `  const available = collections.filter(topic => missingMaterials(topic, selection).length > 0);
  if (creating) {
    return <AddMaterialsDialog mode="create" initialMaterials={selection}
      onClose={() => setCreating(false)}
      onDone={({ workspace }) => {
        if (workspace) router.push(readingCollectionRoute(workspace.workspace_id, selection[0].content_workspace_id));
      }} />;
  }

  return (`],
    ['            {material.title}\n          </p>', '            {selection.map(row => row.title).join(" · ")}\n          </p>'],
    [/                  void addReadingWorkspaceMaterial\([\s\S]*?                    \.then\(onAssigned\)/, `                  void (async () => {
                    for (const item of missingMaterials(collection, selection)) {
                      await addReadingWorkspaceMaterial(collection.workspace_id, item.material_id, false, collection.content_workspace_id);
                    }
                    await onAssigned();
                  })()`],
  ],
  [`${library}AddMaterialsDialog.tsx`]: [
    ["  importReadingUrls,", "  importReadingUrls,\n  importLibraryLinks,"],
    ['import { WatchingBrowser }', 'import { visibleTopics } from "@/leornian/reading-library";\nimport { WatchingBrowser }'],
    ["  mode,\n  workspaceId,", "  mode,\n  initialMaterials = [],\n  workspaceId,"],
    ["  mode: AddMaterialsMode;", "  mode: AddMaterialsMode;\n  initialMaterials?: ReadingLibraryMaterial[];"],
    ["onDone: (result: { workspace?: ReadingWorkspace })", "onDone: (result: { workspace?: ReadingWorkspace; materialIds?: string[] })"],
    ["useState<PendingItem[]>([])", `useState<PendingItem[]>(() => initialMaterials.map(material => ({
    key: \`library:\${material.material_id}\`, kind: "library", label: material.title, material, decision: "reuse",
  })))`],
    ["        const label = url.replace", `        if (mode === "upload") {
          onDone({ materialIds: await importLibraryLinks([url]) });
          return;
        }
        const label = url.replace`],
    [/      \} else if \(urlsToImport.length\) \{\n        \/\/ Library-only upload:[\s\S]*?      onDone\(\{ workspace \}\);/,
      `      } else if (urlsToImport.length) {
        materialIds.push(...await importLibraryLinks(urlsToImport));
      }

      onDone({ workspace, materialIds: [...new Set(materialIds)] });`],
    ["  const collections = item.match?.collections ?? [];", "  const collections = visibleTopics(item.match?.collections ?? []);"],
    ['                : t("Upload")}', '                : items.length === 1 ? t("reading.uploadAndOpen") : t("Upload")}'],
    ['const [showPicker, setShowPicker] = useState(false);', 'const [showPicker, setShowPicker] = useState(mode === "create" && !initialMaterials.length);'],
  ],
  [`${library}ReadingFolder.tsx`]: [
    [/\bREADING_HOME\b/g, "READING_TOPICS", 4],
    ['{t("Immersive Reading")}', '{t("Collections")}'],
    ['{t("Start reading")}', '{t("reading.readTopic")}'],
    ['t("Open in reader")', 't("reading.single")'],
    ["  activateReadingMaterial,", "  openReadingDocument,"],
    [/\/\*\*\n \* A collection opened like a folder:[\s\S]*?\*\/\n/, ""],
    [/      await activateReadingMaterial\(folderId,[\s\S]*?    router.push\(readerHref\);/,
      `      const id = await openReadingDocument(tab.material.material_id, contentWorkspace);
      router.push(readingCollectionRoute(id, contentWorkspace));
    } catch {
      setError(t("reading.openFailed"));
      setOpening(null);
    }`],
  ],
  [`${reader}ReadingBar.tsx`]: [
    ['import Tooltip from', `import { isDocumentReader, visibleTopics } from "@/leornian/reading-library";
import { scopedUrl } from "@/lib/workspace-scope";
import Link from "next/link";
import Tooltip from`],
    ["(await fetchReadingCollectionIndex()).map", "visibleTopics(await fetchReadingCollectionIndex()).map"],
    ['        <span className="dt-reading-collection', `        {isDocumentReader(collectionId) ? <>
          <Link href={scopedUrl(READING_HOME)} className="shrink-0 rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-muted">
            {t("Material library")}
          </Link>
          <span className="min-w-0 truncate px-1 text-xs font-medium">{activeDocument?.material.title || title}</span>
        </> : <>
        <span className="dt-reading-collection`],
    ["        </span>\n      </nav>", "        </span>\n        </>}\n      </nav>"],
    ['<WorkspaceMenu sections={menuSections} collection={collection} />',
      '<WorkspaceMenu sections={menuSections} collection={collection} single={isDocumentReader(collectionId)} />'],
  ],
  [`${reader}WorkspaceMenu.tsx`]: [
    ["export function WorkspaceMenu({", "export function WorkspaceMenu({\n  single = false,"],
    ["  collection: WorkspaceMenuItem[];", "  collection: WorkspaceMenuItem[];\n  single?: boolean;"],
    ['["collection", t("Collection"), collection]', '["collection", single ? t("Material library") : t("Collection"), collection]'],
  ],
  [`${reader}SourceNavigator.tsx`]: [
    ["  onRemoveMaterial: (material: ReadingLibraryMaterial) => void;", "  onRemoveMaterial?: (material: ReadingLibraryMaterial) => void;"],
    ['                        <Tooltip label={t("Remove from collection")}>', '                        {onRemoveMaterial && <Tooltip label={t("Remove from collection")}>'],
    ["                        </Tooltip>\n                      </div>\n", "                        </Tooltip>}\n                      </div>\n"],
  ],
  [`${reader}ReadingWorkspace.tsx`]: [
    ['import { scopedUrl }', 'import { isDocumentReader } from "@/leornian/reading-library";\nimport { scopedUrl }'],
    ["onRemoveMaterial={setRemoveTarget}", "onRemoveMaterial={isDocumentReader(workspaceId) ? undefined : setRemoveTarget}"],
  ],
  "components/layout/instance-crumbs.tsx": [
    ["import { fetchReadingCollectionIndex }", "import { visibleTopics } from '@/leornian/reading-library'\nimport { fetchReadingCollectionIndex }"],
    ["(await fetchReadingCollectionIndex()).map", "visibleTopics(await fetchReadingCollectionIndex()).map"],
    [/\bREADING_HOME\b/g, "READING_TOPICS", 2],
  ],
  "components/chat/preview/FilePreviewDrawer.tsx": [
    ["import { createReadingWorkspace }", "import { openReadingDocument }"],
    [/      const workspace = await createReadingWorkspace\(\{[\s\S]*?      router.push\(readingCollectionRoute\(workspace.workspace_id\)\);/,
      `      const reader = await openReadingDocument(material.material_id);
      onClose();
      router.push(readingCollectionRoute(reader));`],
  ],
};
