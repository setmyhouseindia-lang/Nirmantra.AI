import { useState } from "react";
import PublicNav from "@/components/PublicNav";
import Footer from "@/components/Footer";
import api from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "sonner";
import { Mail, MessageSquare, MapPin, Loader2, CheckCircle2 } from "lucide-react";

export default function Contact() {
  const [form, setForm] = useState({ name: "", email: "", phone: "", message: "" });
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async () => {
    if (!form.name || !form.email || !form.message) { toast.error("Please fill name, email and message"); return; }
    setSaving(true);
    try {
      await api.post("/contact", form);
      setDone(true);
      toast.success("Message sent! We'll get back to you soon.");
    } catch {
      toast.error("Failed to send. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-white">
      <PublicNav />
      <main className="max-w-6xl mx-auto px-6 py-16 lg:py-20 grid grid-cols-1 lg:grid-cols-2 gap-12">
        <div>
          <p className="text-sm font-semibold uppercase tracking-wider text-[#C25E30]">Contact us</p>
          <h1 className="mt-3 font-display text-4xl lg:text-5xl tracking-tighter font-extrabold text-slate-900">Let's talk about your build.</h1>
          <p className="mt-5 text-slate-600 leading-relaxed max-w-md">
            Have a question about your project or how BuildGuard works? Send us a message and our team will respond within one business day.
          </p>
          <div className="mt-10 space-y-5">
            {[[Mail, "Email", "support@buildguard.in"], [MessageSquare, "Advisory", "Independent experts, no sales pressure"], [MapPin, "Serving", "Homeowners across India"]].map(([Icon, t, d], i) => (
              <div key={i} className="flex items-center gap-4">
                <div className="h-11 w-11 rounded-xl bg-[#C25E30]/10 flex items-center justify-center">
                  <Icon className="h-5 w-5 text-[#C25E30]" strokeWidth={1.6} />
                </div>
                <div>
                  <p className="text-sm font-semibold text-slate-900">{t}</p>
                  <p className="text-sm text-slate-500">{d}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="card-premium rounded-2xl p-8">
          {done ? (
            <div className="h-full flex flex-col items-center justify-center text-center py-10" data-testid="contact-success">
              <CheckCircle2 className="h-12 w-12 text-[#C25E30] mb-4" strokeWidth={1.5} />
              <h3 className="font-display text-2xl font-bold text-slate-900">Thank you!</h3>
              <p className="mt-2 text-slate-500">Your message has been received. We'll be in touch shortly.</p>
            </div>
          ) : (
            <div className="space-y-5">
              <h3 className="font-display text-2xl font-bold text-slate-900">Send a message</h3>
              <div>
                <Label>Full name *</Label>
                <Input data-testid="contact-name" className="rounded-xl mt-1.5" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <Label>Email *</Label>
                  <Input data-testid="contact-email" type="email" className="rounded-xl mt-1.5" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
                </div>
                <div>
                  <Label>Phone</Label>
                  <Input data-testid="contact-phone" className="rounded-xl mt-1.5" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
                </div>
              </div>
              <div>
                <Label>Message *</Label>
                <Textarea data-testid="contact-message" className="rounded-xl mt-1.5 min-h-[120px]" value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} />
              </div>
              <Button data-testid="contact-submit" onClick={submit} disabled={saving}
                className="w-full bg-[#C25E30] hover:bg-[#a94e26] text-white rounded-xl h-11 transition-colors">
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Send message"}
              </Button>
            </div>
          )}
        </div>
      </main>
      <Footer />
    </div>
  );
}
