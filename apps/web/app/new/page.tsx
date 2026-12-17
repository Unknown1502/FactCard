"use client";
import { useRouter } from "next/navigation";
import SetupForm from "@/components/SetupForm";
import { PageHeader } from "@/components/ui";

export default function NewResearch() {
  const router = useRouter();
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="New competitor audit" intro="Tell FactCard what you sell and which claim you want to test. It will only use the public pages you provide." />
      <SetupForm onCreated={(id) => router.push(`/runs/${id}`)} />
    </div>
  );
}
