// Explicit, conservative first-link setup. Never register APO, elevate,
// modify registry or overwrite existing DLLs. Complex root configs stay manual.
using System;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Security.Cryptography;

namespace VoxForgeMic {
    static class SetupLink {
        internal const string Block="\r\n# BEGIN VOXFORGE MANAGED LINK\r\nDevice: all\r\nChannel: all\r\nInclude: voxforge-mic.txt\r\n# END VOXFORGE MANAGED LINK\r\n";
        static readonly string[] Dlls={"VoxForgeMono-vst2.dll","VoxForgeStereo-vst2.dll"};
        static readonly UTF8Encoding Utf8=new UTF8Encoding(false,true);
        static bool Equal(byte[] a,byte[] b){
            if(a.Length!=b.Length)return false;
            for(int i=0;i<a.Length;i++)if(a[i]!=b[i])return false;
            return true;
        }
        static byte[] Read(string path,int limit){
            ConfigStore.CheckLocalPath(path,Path.GetFileName(path));
            using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)){
                if(f.Length>limit)throw new IOException("Файл слишком большой.");
                byte[] b=new byte[(int)f.Length];int pos=0;
                while(pos<b.Length){int n=f.Read(b,pos,b.Length-pos);if(n==0)throw new IOException("Файл изменился.");pos+=n;}
                return b;
            }
        }
        static string Decode(byte[] b){
            string s=Utf8.GetString(b);
            if(s.Length>0&&s[0]=='\ufeff')s=s.Substring(1);
            if(s.IndexOf('\0')>=0||s.Replace("\r\n","\n").IndexOf('\r')>=0)throw new IOException("Неподдерживаемая кодировка или окончания строк.");
            return s;
        }
        static void ValidateFlat(string root,bool exampleAllowed,string dir){
            foreach(string raw in root.Replace("\r\n","\n").Split('\n')){
                string line=raw.Trim();
                if(line==""||line.StartsWith("#",StringComparison.Ordinal))continue;
                // Strictly limited non-structural commands. Unknown, nested or
                // conditional scopes require manual review, not a guessed edit.
                if(Regex.IsMatch(line,@"\APreamp:\s*[+-]?\d+(?:\.\d+)?\s+dB\z",RegexOptions.CultureInvariant))continue;
                if(Regex.IsMatch(line,@"\AFilter(?:\s+\d+)?:\s*(?:ON|OFF)\s+[A-Za-z0-9 .+\-]+\z",RegexOptions.CultureInvariant))continue;
                if(Regex.IsMatch(line,@"\AGraphicEQ:\s*[0-9.; +\-]+\z",RegexOptions.CultureInvariant))continue;
                if(line=="Device: all"||line=="Channel: all")continue;
                if(exampleAllowed&&line=="Include: example.txt"){
                    ValidateFlat(Decode(Read(Path.Combine(dir,"example.txt"),65536)),false,dir);continue;
                }
                throw new IOException("Сложная конфигурация APO. Автоматическое подключение запрещено; используйте Editor.");
            }
        }
        static bool Ends(byte[] data,byte[] tail){
            if(data.Length<tail.Length)return false;
            int offset=data.Length-tail.Length;
            for(int i=0;i<tail.Length;i++)if(data[offset+i]!=tail[i])return false;
            return true;
        }
        internal static byte[] Plan(byte[] data,bool attach,string dir){
            string text=Decode(data);
            byte[] tail=Encoding.ASCII.GetBytes(Block);
            bool linked=Ends(data,tail);
            if(linked){
                byte[] original=new byte[data.Length-tail.Length];Array.Copy(data,original,original.Length);
                if(Decode(original).IndexOf("voxforge",StringComparison.OrdinalIgnoreCase)>=0)
                    throw new IOException("Обнаружена дополнительная ссылка VoxForge.");
                // Revalidate the original and its allowed Include even on a no-op attach.
                // A user may have changed example.txt after the original setup.
                // Detach remains available to recover from a now-complex config.
                if(attach){ValidateFlat(Decode(original),true,dir);return data;}
                return original;
            }
            if(text.IndexOf("voxforge",StringComparison.OrdinalIgnoreCase)>=0)
                throw new IOException("Найдена другая ссылка VoxForge. Проверьте Editor вручную.");
            if(!attach)return data;
            ValidateFlat(text,true,dir);
            byte[] next=new byte[data.Length+tail.Length];
            Array.Copy(data,next,data.Length);Array.Copy(tail,0,next,data.Length,tail.Length);
            return next;
        }
        static void WriteNew(string path,byte[] b){
            using(var f=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None,4096,FileOptions.WriteThrough)){
                f.Write(b,0,b.Length);f.Flush(true);
            }
        }
        internal static string Change(string root,byte[] expected,bool attach){
            root=ConfigStore.CheckLocalPath(root,"config.txt");
            string dir=Path.GetDirectoryName(root);
            byte[] actual=Read(root,65536);
            if(!Equal(expected,actual))throw new IOException("config.txt изменился. Повторите проверку.");
            byte[] next=Plan(actual,attach,dir);
            if(Equal(actual,next))return null;
            // Attachment begins disabled so a configuration reload cannot
            // unexpectedly enable a live effect.
            if(attach&&VoiceConfig.Parse(ConfigStore.Read(Path.Combine(dir,"voxforge-mic.txt"))).Enabled)
                throw new IOException("Сначала отключите эффект в отдельном файле VoxForge.");
            string id=Guid.NewGuid().ToString("N"),temp=Path.Combine(dir,".voxforge-link-"+id+".tmp"),
                backup=Path.Combine(dir,"config-before-voxforge-"+id+".bak");
            bool created=false;
            try{
                WriteNew(temp,next);created=true;
                if(!Equal(Read(root,65536),expected)||!Equal(Plan(expected,attach,dir),next))
                    throw new IOException("Конфигурация изменилась перед записью.");
                // Recheck the fragment after preparing the replacement and validating
                // included files. This narrows (but cannot eliminate) the external edit race.
                if(attach&&VoiceConfig.Parse(ConfigStore.Read(Path.Combine(dir,"voxforge-mic.txt"))).Enabled)
                    throw new IOException("Эффект был включён во время подготовки. Отключите его и повторите попытку.");
                File.Replace(temp,root,backup,false);
                if(!Equal(Read(backup,65536),expected)||!Equal(Read(root,65536),next))
                    throw new IOException("Параллельное изменение. Проверьте резервную копию: "+backup);
                return backup;
            }finally{if(created&&File.Exists(temp))File.Delete(temp);}
        }
        internal static byte[] Snapshot(string root){return Read(ConfigStore.CheckLocalPath(root,"config.txt"),65536);}
        static string Hash(byte[] bytes){
            using(var hash=SHA256.Create()){return BitConverter.ToString(hash.ComputeHash(bytes)).Replace("-","");}
        }
        static bool SameHash(byte[] a,byte[] b){return String.Equals(Hash(a),Hash(b),StringComparison.Ordinal);}
        internal static bool MatchesPackage(byte[] bytes,string expected){return expected!=null&&expected.Length==64&&String.Equals(Hash(bytes),expected,StringComparison.OrdinalIgnoreCase);}
        internal static void CopyPlugins(string package,string destination,string[] expectedHashes){
            if(expectedHashes==null||expectedHashes.Length!=2)throw new IOException("Отсутствуют контрольные суммы комплекта.");
            // Preflight both files before copying either. Existing distinct DLLs
            // must never be replaced. No directory creation in system paths.
            byte[][] bytes=new byte[2][];
            for(int i=0;i<2;i++){
                string src=Path.Combine(package,Dlls[i]),dst=Path.Combine(destination,Dlls[i]);
                bytes[i]=Read(src,16*1024*1024);
                if(bytes[i].Length<1024||bytes[i][0]!=77||bytes[i][1]!=90||!MatchesPackage(bytes[i],expectedHashes[i]))throw new IOException("DLL не соответствует исходной сборке VoxForge: "+Dlls[i]);
                ConfigStore.CheckLocalPath(dst,Dlls[i]);
                if(File.Exists(dst)&&!SameHash(bytes[i],Read(dst,16*1024*1024)))
                    throw new IOException("Существует другая версия "+Dlls[i]+". Файл не изменён.");
            }
            for(int i=0;i<2;i++){
                string dst=Path.Combine(destination,Dlls[i]);
                if(!File.Exists(dst)){
                    string temp=Path.Combine(destination,".voxforge-"+Guid.NewGuid().ToString("N")+".tmp");
                    bool created=false;
                    try{WriteNew(temp,bytes[i]);created=true;File.Move(temp,dst);}
                    finally{if(created&&File.Exists(temp))File.Delete(temp);}
                }
                if(!SameHash(bytes[i],Read(dst,16*1024*1024)))throw new IOException("Хеш DLL не совпал.");
            }
        }
        // All file operations require the UI's explicit confirmation.
        // On interruption the fragment is either absent or disabled; root is
        // edited last. Existing unrelated profiles or binaries are preserved.
        internal static string Prepare(string package,string vstDir,string fragment,VoiceConfig requested,string[] hashes){
            fragment=ConfigStore.CheckPath(fragment);
            string dir=Path.GetDirectoryName(fragment),root=Path.Combine(dir,"config.txt");
            byte[] snapshot=Snapshot(root);
            Plan(snapshot,true,dir);
            if(requested.Enabled)throw new IOException("Подготовка разрешена только с выключенным эффектом.");
            string wanted=requested.Render();
            string existing=null;
            if(File.Exists(fragment)){
                existing=ConfigStore.Read(fragment);
                VoiceConfig current=VoiceConfig.Parse(existing);
                if(current.Enabled||!String.Equals(current.Guid,requested.Guid,StringComparison.OrdinalIgnoreCase)||current.Channels!=requested.Channels)
                    throw new IOException("Существующий профиль включён или относится к другому микрофону. Откройте его вручную.");
            }
            CopyPlugins(package,vstDir,hashes);
            if(!Equal(Snapshot(root),snapshot))throw new IOException("config.txt изменился во время подготовки.");
            if(existing==null)ConfigStore.Write(fragment,null,VoiceConfig.Parse(wanted));
            else if(ConfigStore.Read(fragment)!=existing)throw new IOException("Профиль изменился во время подготовки.");
            return Change(root,snapshot,true);
        }
        internal static void SelfTest(string root){
            string dir=Path.Combine(root,"link-test");Directory.CreateDirectory(dir);
            string config=Path.Combine(dir,"config.txt"),fragment=Path.Combine(dir,"voxforge-mic.txt");
            byte[] original=new UTF8Encoding(true).GetPreamble();
            byte[] body=Encoding.UTF8.GetBytes("# test\nPreamp: -6 dB\nInclude: example.txt");
            Array.Resize(ref original,original.Length+body.Length);Array.Copy(body,0,original,3,body.Length);
            File.WriteAllBytes(config,original);File.WriteAllText(Path.Combine(dir,"example.txt"),"Filter 1: ON PK Fc 100 Hz Gain -2 dB Q 1");
            ConfigStore.Write(fragment,null,new VoiceConfig{Guid="{12345678-abcd-4321-abcd-1234567890ab}",Enabled=false});
            string backup=Change(config,original,true);
            Controller.Check(Equal(File.ReadAllBytes(backup),original),"root backup byte exact");
            byte[] linked=Snapshot(config);Controller.Check(Ends(linked,Encoding.ASCII.GetBytes(Block)),"managed link");
            Controller.Check(Change(config,linked,true)==null,"no duplicate link");
            string example=Path.Combine(dir,"example.txt");
            File.WriteAllText(example,"Include: voxforge-mic.txt");
            bool unsafeRepeat=false;try{Change(config,linked,true);}catch(IOException){unsafeRepeat=true;}
            Controller.Check(unsafeRepeat&&Equal(Snapshot(config),linked),"changed nested include refused on repeat attach");
            File.Delete(example);
            bool missingRepeat=false;try{Change(config,linked,true);}catch(IOException){missingRepeat=true;}
            Controller.Check(missingRepeat&&Equal(Snapshot(config),linked),"missing include refused on repeat attach");
            // A broken nested file must not prevent recovery via exact detach.
            Change(config,linked,false);
            File.WriteAllText(example,"Filter 1: ON PK Fc 100 Hz Gain -2 dB Q 1");Controller.Check(Equal(Snapshot(config),original),"exact detach");
            foreach(string bad in new[]{"If: 1","Include: nested.txt","Device: USB","Channel: L","Eval: x=1","Include: voxforge-mic.txt"}){
                bool refused=false;try{Plan(Encoding.ASCII.GetBytes(bad),true,dir);}catch(IOException){refused=true;}
                Controller.Check(refused,"complex config refused");
            }
            bool stale=false;try{Change(config,linked,true);}catch(IOException){stale=true;}
            Controller.Check(stale,"stale root refused");
            var active=VoiceConfig.Parse(ConfigStore.Read(fragment));active.Enabled=true;
            ConfigStore.Write(fragment,ConfigStore.Read(fragment),active);
            bool activeRefused=false;try{Change(config,original,true);}catch(IOException){activeRefused=true;}
            Controller.Check(activeRefused&&Equal(Snapshot(config),original),"enabled first attachment refused");
            string src=Path.Combine(dir,"src"),dst=Path.Combine(dir,"dst");Directory.CreateDirectory(src);Directory.CreateDirectory(dst);
            byte[] mock=new byte[2048];mock[0]=77;mock[1]=90;
            foreach(string dll in Dlls)File.WriteAllBytes(Path.Combine(src,dll),mock);
            string[] expectedHashes={Hash(mock),Hash(mock)};
            CopyPlugins(src,dst,expectedHashes);CopyPlugins(src,dst,expectedHashes);
            mock[100]=1;File.WriteAllBytes(Path.Combine(dst,Dlls[1]),mock);
            bool conflict=false;try{CopyPlugins(src,dst,expectedHashes);}catch(IOException){conflict=true;}
            Controller.Check(conflict&&File.ReadAllBytes(Path.Combine(dst,Dlls[1]))[100]==1,"foreign DLL preserved");
            File.WriteAllBytes(Path.Combine(src,Dlls[1]),mock);
            string clean=Path.Combine(dir,"clean");Directory.CreateDirectory(clean);
            bool tampered=false;try{CopyPlugins(src,clean,expectedHashes);}catch(IOException){tampered=true;}
            Controller.Check(tampered&&Directory.GetFiles(clean).Length==0,"tampered source refused before either copy");
            // End-to-end preparation in temporary local directories, with
            // an actual root replace, DLL copies and disabled config.
            mock[100]=0;File.WriteAllBytes(Path.Combine(src,Dlls[1]),mock);
            string prep=Path.Combine(dir,"prep");Directory.CreateDirectory(prep);
            string pr=Path.Combine(prep,"config.txt"),pf=Path.Combine(prep,"voxforge-mic.txt");
            File.WriteAllText(pr,"# existing\nPreamp: -2 dB\n");
            var request=new VoiceConfig{Guid="{12345678-abcd-4321-abcd-1234567890ab}",Enabled=false,Pitch=6};
            string prepBackup=Prepare(src,clean,pf,request,expectedHashes);
            Controller.Check(File.Exists(prepBackup)&&!VoiceConfig.Parse(ConfigStore.Read(pf)).Enabled,"prepared disabled profile");
            Controller.Check(Ends(Snapshot(pr),Encoding.ASCII.GetBytes(Block))&&Directory.GetFiles(clean).Length==2,"prepared link and DLLs");
            Controller.Check(Prepare(src,clean,pf,request,expectedHashes)==null,"prepare idempotent");
            request.Guid="{22345678-abcd-4321-abcd-1234567890ab}";
            bool foreignProfile=false;try{Prepare(src,clean,pf,request,expectedHashes);}catch(IOException){foreignProfile=true;}
            Controller.Check(foreignProfile&&VoiceConfig.Parse(ConfigStore.Read(pf)).Guid.StartsWith("{12345678"),"foreign profile preserved");

        }
    }
}
