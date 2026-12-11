import { useEffect, useState } from "react";
import { api, type MailStatus } from "../api";
import { useMonth } from "../App";
import { Badge, Button, Card, Table, useToast } from "../components/ui";

const STAGES: [string, string, string][] = [
  ["parse", "① 파싱 검토", "업로드한 파일의 학교·기간·품목이 맞는지 확인"],
  ["mapping", "② 매핑 검토", "품목별 공급처 지정 확인 (미매핑이 있으면 자동 모드여도 멈춤)"],
  ["send", "④ 발송 승인", "공급처에 메일을 보내기 전 최종 확인 (주차별)"],
];

export default function SettingsPage() {
  const { refresh } = useMonth();
  const toast = useToast();
  const [wf, setWf] = useState<Record<string, string>>({});
  const [mail, setMail] = useState<MailStatus | null>(null);
  const [audit, setAudit] = useState<{ at: string; actor: string; action: string; detail: string }[]>([]);
  useEffect(() => {
    api.workflow().then(setWf);
    api.mailStatus().then(setMail);
    api.audit().then(setAudit);
  }, []);
  const set = async (stage: string, mode: string) => {
    setWf(await api.setWorkflow({ [stage]: mode }));
    toast("저장했습니다", "ok");
    refresh();
  };
  return (
    <div className="flex flex-col gap-4">
      <Card title="단계별 진행 방식">
        <Table head={["단계", "설명", "방식"]}>
          {STAGES.map(([k, label, desc]) => (
            <tr key={k}>
              <td className="font-medium">{label}</td>
              <td className="text-[12px] text-ink-2">{desc}</td>
              <td className="whitespace-nowrap">
                <Button kind={wf[k] === "approve" ? "primary" : "default"} onClick={() => set(k, "approve")}>담당자 승인 후 진행</Button>{" "}
                <Button kind={wf[k] === "auto" ? "primary" : "default"} onClick={() => set(k, "auto")}>자동 진행</Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>

      <Card title="메일(Gmail) 연결">
        {mail && (
          <div className="flex flex-col gap-2 text-[13px]">
            <div>상태: {mail.configured ? <Badge tone="ok">연결됨 ({mail.smtp_user})</Badge> : <Badge tone="warn">미설정</Badge>}{" "}
              {mail.test_mode ? <Badge tone="warn">테스트 모드 → {mail.test_recipient || "(받을 주소 미설정)"}</Badge> : <Badge tone="bad">실제 발송 모드</Badge>}</div>
            <ol className="list-decimal pl-5 text-ink-2">
              <li>회사 Google 계정에서 <b>2단계 인증</b>을 켜고, <b>앱 비밀번호</b>(16자리)를 만듭니다.</li>
              <li>프로그램 폴더의 <code>.env.example</code>을 복사해 <code>.env</code>로 이름을 바꾸고 <code>SMTP_USER</code>(Gmail 주소)와 <code>SMTP_PASSWORD</code>(앱 비밀번호)를 적습니다.</li>
              <li>처음에는 <code>MAIL_TEST_MODE=true</code>로 두면 모든 메일이 내 주소로만 갑니다. 확인이 끝나면 <code>false</code>로 바꾸고 프로그램을 다시 켭니다.</li>
            </ol>
            <div className="text-[12px] text-ink-3">비밀번호는 보안을 위해 화면이나 DB에 저장하지 않고 .env 파일에만 둡니다.</div>
          </div>
        )}
      </Card>

      <Card title="작업 기록 (최근 100건)">
        <div className="max-h-96 overflow-auto">
          <Table head={["일시", "작업", "내용"]}>
            {audit.map((a, i) => (
              <tr key={i}><td className="whitespace-nowrap num">{a.at.replace("T", " ")}</td><td>{a.action}</td><td className="text-[12px] text-ink-2">{a.detail}</td></tr>
            ))}
          </Table>
        </div>
      </Card>
    </div>
  );
}
