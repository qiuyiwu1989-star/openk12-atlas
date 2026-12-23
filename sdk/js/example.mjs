import {Atlas} from './atlas.mjs';

const atlas = new Atlas(process.argv[2]);
const info = await atlas.index();
console.log(info.name, info.version);
const [match] = await atlas.search('带余除法', 1);
if (!match) throw new Error('没有找到示例能力点。');
const cap = await atlas.capability(match.id);
console.log(cap.id, cap.statement);
console.log('第一套诊断题数', cap.diagnostics?.items.length ?? 0);
if (info.endpoints.lessons) {
  const catalog = await atlas.lessons();
  const book = catalog.stages[0].subjects[0].publishers[0].volumes[0];
  const volume = await atlas.volume(book.id);
  console.log(volume.name, volume.units[0].lessons[0].title);
} else {
  console.log('当前服务的接口总览尚未列出教材目录。');
}
