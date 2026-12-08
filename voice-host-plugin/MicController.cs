// Portable Windows Forms controller. No audio capture, registry writes,
// driver install, or automatic modification of Equalizer APO's root config.
using System;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;

namespace VoxForgeMic {
    sealed class VoiceConfig {
        internal string Guid;
        internal int Channels=1;
        internal decimal Pitch=-5,Formant=-3,Gain=65;
        internal bool Enabled=true;
        const string Header="# VoxForge Voice Preview - capture only";
        static readonly CultureInfo Inv=CultureInfo.InvariantCulture;
        static readonly Regex Pattern=new Regex(
            @"\A# VoxForge Voice Preview - capture only\nIf: stage == ""capture"" and tolower\(deviceGuid\) == ""(?<guid>\{[0-9a-fA-F-]{36}\})""\n  VSTPlugin: Library ""VoxForge(?<kind>Mono|Stereo)-vst2\.dll"" Pitch (?<p>[0-9]+(?:\.[0-9]{1,8})?) Formant (?<f>[0-9]+(?:\.[0-9]{1,8})?) Gain (?<g>[0-9]+(?:\.[0-9]{1,8})?) Effect 0\nEndIf:\n?\z",
            RegexOptions.CultureInvariant,TimeSpan.FromMilliseconds(100));
        // Disabled block uses exactly the same scope with every active line commented.
        internal string Render(){
            System.Guid g;
            if(!System.Guid.TryParseExact(Guid,"B",out g)||g==System.Guid.Empty||Channels<1||Channels>2||
                Pitch< -12||Pitch>12||Formant< -6||Formant>6||Gain<0||Gain>100)
                throw new InvalidDataException("Проверьте GUID, каналы и параметры голоса.");
            string prefix=Enabled?"":"# ";
            return Header+"\r\n"+prefix+"If: stage == \"capture\" and tolower(deviceGuid) == \""+g.ToString("B")+"\"\r\n"+
                prefix+"  VSTPlugin: Library \"VoxForge"+(Channels==1?"Mono":"Stereo")+"-vst2.dll\" Pitch "+Norm((Pitch+12)/24)+
                " Formant "+Norm((Formant+6)/12)+" Gain "+Norm(Gain/100)+" Effect 0\r\n"+prefix+"EndIf:\r\n";
        }
        static string Norm(decimal d){return d.ToString("0.########",Inv);}
        static decimal Number(Group g){
            decimal v;if(!decimal.TryParse(g.Value,NumberStyles.AllowDecimalPoint,Inv,out v)||v<0||v>1)
                throw new InvalidDataException("Некорректный параметр в файле.");
            return v;
        }
        internal static VoiceConfig Parse(string text){
            if(text==null||text.Length>4096)throw new InvalidDataException("Файл слишком большой.");
            string s=text.Replace("\r\n","\n");
            // Optional capture in a backreference is not portable across regex engines:
            // normalize the exact disabled shape before parsing the active grammar.
            bool enabled=true;
            if(s.StartsWith(Header+"\n# If: ",StringComparison.Ordinal)){
                string[] lines=s.Split('\n');
                if(lines.Length<4||lines.Length>5||!lines[2].StartsWith("#   VSTPlugin: ",StringComparison.Ordinal)||
                    lines[3]!="# EndIf:"||(lines.Length==5&&lines[4]!=""))
                    throw new InvalidDataException("Неизвестная структура выключенного эффекта.");
                for(int i=1;i<=3;i++)lines[i]=lines[i].Substring(2);
                s=String.Join("\n",lines);enabled=false;
            }
            // Match the exact active shape; no arbitrary commands or paths.
            var m=Pattern.Match(s);
            System.Guid guid;
            if(!m.Success||
                !System.Guid.TryParseExact(m.Groups["guid"].Value,"B",out guid)||guid==System.Guid.Empty)
                throw new InvalidDataException("Это не отдельный файл VoxForge. Изменение запрещено.");
            return new VoiceConfig{Guid=guid.ToString("B"),Channels=m.Groups["kind"].Value=="Mono"?1:2,
                Pitch=Math.Round(Number(m.Groups["p"])*24-12,2),
                Formant=Math.Round(Number(m.Groups["f"])*12-6,2),
                Gain=Math.Round(Number(m.Groups["g"])*100,2),Enabled=enabled};
        }
    }

    static class ConfigStore {
        internal static string CheckPath(string path){
            string full=Path.GetFullPath(path);
            if(!String.Equals(Path.GetFileName(full),"voxforge-mic.txt",StringComparison.OrdinalIgnoreCase)||
                full.Length>240||full.Length<4||full[1]!=':'||full[2]!='\\'||full.Substring(2).Contains(":")||
                new DriveInfo(Path.GetPathRoot(full)).DriveType!=DriveType.Fixed)
                throw new IOException("Разрешён только voxforge-mic.txt на локальном диске.");
            DirectoryInfo dir=new DirectoryInfo(Path.GetDirectoryName(full));
            for(var current=dir;current!=null;current=current.Parent)
                if(!current.Exists||(current.Attributes&FileAttributes.ReparsePoint)!=0)
                    throw new IOException("Папка отсутствует или является ссылкой.");
            if(File.Exists(full)&&(File.GetAttributes(full)&FileAttributes.ReparsePoint)!=0)
                throw new IOException("Ссылки на файлы не поддерживаются.");
            return full;
        }
        internal static string Read(string path){
            return ReadBounded(CheckPath(path));
        }
        static string ReadBounded(string path){
            if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new IOException("Ссылки на файлы не поддерживаются.");
            using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)){
                if(f.Length<1||f.Length>4096)throw new InvalidDataException("Файл превышает лимит.");
                byte[] b=new byte[(int)f.Length];int pos=0;
                while(pos<b.Length){int n=f.Read(b,pos,b.Length-pos);if(n==0)throw new IOException("Файл изменился.");pos+=n;}
                foreach(byte x in b)if(x>127||x==0)throw new InvalidDataException("Неизвестная кодировка.");
                return Encoding.ASCII.GetString(b);
            }
        }
        // Only our dedicated fragment. Caller must explicitly choose it and save.
        // Optimistic snapshot check plus a backup of the actual displaced file.
        internal static string Write(string path,string expected,VoiceConfig config){
            path=CheckPath(path);
            string desired=config.Render();
            VoiceConfig.Parse(desired);
            if(expected==null){
                if(File.Exists(path))throw new IOException("Файл уже существует. Откройте его заново.");
            }else{
                VoiceConfig.Parse(expected);
                if(!String.Equals(Read(path),expected,StringComparison.Ordinal))
                    throw new IOException("Файл изменился вне VoxForge. Откройте его заново.");
            }
            string dir=Path.GetDirectoryName(path),id=System.Guid.NewGuid().ToString("N");
            string temp=Path.Combine(dir,".voxforge-"+id+".tmp");
            string backup=expected==null?null:Path.Combine(dir,"voxforge-mic-"+id+".bak");
            bool created=false;
            try{
                using(var f=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None,4096,FileOptions.WriteThrough)){
                    created=true;byte[] b=Encoding.ASCII.GetBytes(desired);f.Write(b,0,b.Length);f.Flush(true);
                }
                CheckPath(path);
                if(expected==null)File.Move(temp,path); // never overwrite
                else{
                    if(!String.Equals(Read(path),expected,StringComparison.Ordinal))
                        throw new IOException("Файл изменился перед сохранением. Откройте его заново.");
                    File.Replace(temp,path,backup,false);
                    // Preserve displaced bytes on races; do not silently overwrite again.
                    if(!String.Equals(ReadBounded(backup),expected,StringComparison.Ordinal))
                        throw new IOException("Обнаружена параллельная запись. Резервная копия сохранена: "+backup);
                }
                if(!String.Equals(Read(path),desired,StringComparison.Ordinal))
                    throw new IOException("Проверка сохранённого файла не прошла.");
                return backup;
            }finally{if(created&&File.Exists(temp))File.Delete(temp);}
        }
    }

    sealed class Controller:Form {
        readonly TextBox guid=new TextBox(),location=new TextBox();
        readonly ComboBox channels=new ComboBox(),preset=new ComboBox();
        readonly NumericUpDown pitch=Number(-12,12,-5),formant=Number(-6,6,-3),gain=Number(0,100,65);
        readonly Label status=new Label();
        readonly Button save=new Button(),disable=new Button();
        string target,expected;
        bool loading;
        static NumericUpDown Number(decimal min,decimal max,decimal val){
            return new NumericUpDown{Minimum=min,Maximum=max,Value=val,DecimalPlaces=2,Increment=.5M,Width=110};
        }
        static Label LabelFor(string s){return new Label{Text=s,AutoSize=true,Margin=new Padding(3,8,8,3)};}
        static Button ButtonFor(string s,EventHandler click){
            var b=new Button{Text=s,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,Padding=new Padding(8,4,8,4)};
            b.Click+=click;return b;
        }
        readonly TableLayoutPanel layout=new TableLayoutPanel();
        void Row(string caption,Control control){
            int row=layout.RowCount++;
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.Controls.Add(LabelFor(caption),0,row);
            control.Margin=new Padding(3,4,3,4);control.Anchor=AnchorStyles.Left|AnchorStyles.Right;
            layout.Controls.Add(control,1,row);
        }
        void Full(Control control){
            int row=layout.RowCount++;
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            control.Dock=DockStyle.Fill;layout.Controls.Add(control,0,row);layout.SetColumnSpan(control,2);
        }
        internal Controller(){
            Text="VoxForge — управление микрофоном (Preview 0.2)";
            AutoScaleMode=AutoScaleMode.Dpi;Font=new Font("Segoe UI",10);
            StartPosition=FormStartPosition.CenterScreen;ClientSize=new Size(700,620);MinimumSize=new Size(570,520);
            var scroll=new Panel{Dock=DockStyle.Fill,AutoScroll=true,Padding=new Padding(20)};
            Controls.Add(scroll);
            layout.Dock=DockStyle.Top;layout.AutoSize=true;layout.AutoSizeMode=AutoSizeMode.GrowAndShrink;
            layout.ColumnCount=2;layout.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,180));
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));scroll.Controls.Add(layout);
            var title=LabelFor("VoxForge Voice");title.Font=new Font(Font.FontFamily,20,FontStyle.Bold);Full(title);
            Full(new Label{Text="Изменяйте голос через уже настроенный Equalizer APO.\r\nСохраняется только отдельный файл VoxForge.",AutoSize=true,MaximumSize=new Size(620,0),Margin=new Padding(3,0,3,12)});
            location.ReadOnly=true;location.Text="Файл не выбран";
            Row("Файл конфигурации",location);
            var fileButtons=new FlowLayoutPanel{AutoSize=true,WrapContents=true};
            fileButtons.Controls.Add(ButtonFor("Открыть файл",delegate{Choose(false);}));
            fileButtons.Controls.Add(ButtonFor("Создать файл",delegate{Choose(true);}));
            Full(fileButtons);
            guid.MaxLength=38;Row("GUID микрофона",guid);
            channels.DropDownStyle=ComboBoxStyle.DropDownList;channels.Items.AddRange(new object[]{"Моно","Стерео"});channels.SelectedIndex=0;
            Row("Каналы",channels);
            preset.DropDownStyle=ComboBoxStyle.DropDownList;preset.Items.AddRange(new object[]{"Глубокий голос","Высокий голос","Лёгкое изменение","Свои настройки"});
            preset.SelectedIndex=0;Row("Пресет",preset);
            Row("Высота, полутоны",pitch);Row("Тембр, полутоны",formant);Row("Громкость, %",gain);
            preset.SelectedIndexChanged+=delegate{
                if(loading||preset.SelectedIndex==3)return;
                loading=true;try{
                    decimal[,] values={{-5,-3,65},{6,-3,65},{-2,-1,65}};
                    int i=preset.SelectedIndex;pitch.Value=values[i,0];formant.Value=values[i,1];gain.Value=values[i,2];
                }finally{loading=false;}
            };
            foreach(var n in new[]{pitch,formant,gain})n.ValueChanged+=delegate{if(!loading)preset.SelectedIndex=3;};
            var buttons=new FlowLayoutPanel{AutoSize=true,WrapContents=true,Margin=new Padding(0,8,0,8)};
            save.Text="Сохранить / включить";disable.Text="Отключить эффект";
            foreach(var b in new[]{save,disable}){b.AutoSize=true;b.Padding=new Padding(10,6,10,6);b.Enabled=false;buttons.Controls.Add(b);}
            save.Click+=delegate{Save(true);};disable.Click+=delegate{Save(false);};Full(buttons);
            status.AutoSize=true;status.MaximumSize=new Size(620,0);status.Text="Выберите отдельный voxforge-mic.txt.";Full(status);
            Full(new Label{Text="Закрытие окна не отключает эффект. Сначала подключите файл через Include в Equalizer APO. Сохранение не подтверждает обработку физического микрофона.",AutoSize=true,MaximumSize=new Size(620,0),ForeColor=SystemColors.GrayText,Margin=new Padding(3,12,3,8)});
        }
        void Choose(bool create){
            try{
                using(FileDialog dialog=create?(FileDialog)new SaveFileDialog():new OpenFileDialog()){
                    dialog.Filter="VoxForge config (voxforge-mic.txt)|voxforge-mic.txt";dialog.FileName="voxforge-mic.txt";dialog.RestoreDirectory=true;
                    if(dialog.ShowDialog(this)!=DialogResult.OK)return;
                    SelectTarget(dialog.FileName,create);
                }
            }catch(Exception e){save.Enabled=false;disable.Enabled=false;status.Text=e.Message+" Откройте нужный файл заново.";}
        }
        internal void SelectTarget(string path,bool create){
            string candidate=ConfigStore.CheckPath(path),snapshot=null;
            VoiceConfig config=null;
            if(create){if(File.Exists(candidate))throw new IOException("Файл существует — используйте «Открыть файл».");}
            else{snapshot=ConfigStore.Read(candidate);config=VoiceConfig.Parse(snapshot);}
            target=candidate;expected=snapshot;location.Text=target;
            if(config!=null){
                loading=true;try{guid.Text=config.Guid;channels.SelectedIndex=config.Channels-1;
                    pitch.Value=config.Pitch;formant.Value=config.Formant;gain.Value=config.Gain;preset.SelectedIndex=3;
                }finally{loading=false;}
            }
            save.Enabled=true;disable.Enabled=expected!=null;
            status.Text=config==null?"Новый файл. Запись произойдёт только по кнопке сохранения.":
                (config.Enabled?"В файле эффект включён.":"В файле эффект выключен.")+" Состояние микрофона не проверено.";
        }
        void Save(bool enabled){
            try{
                var config=new VoiceConfig{Guid=guid.Text.Trim(),Channels=channels.SelectedIndex+1,
                    Pitch=pitch.Value,Formant=formant.Value,Gain=gain.Value,Enabled=enabled};
                ConfigStore.Write(target,expected,config);
                expected=ConfigStore.Read(target);disable.Enabled=true;
                status.Text=(enabled?"Настройки эффекта сохранены.":"Эффект отключён в файле.")+
                    " Проверьте микрофон в приложении. Предыдущий файл сохранён при обновлении.";
            }catch(Exception e){status.Text="Не удалось сохранить: "+e.Message;}
        }
        internal void ExerciseUi(string path,string screenshot){
            SelectTarget(path,true);guid.Text="{12345678-abcd-4321-abcd-1234567890ab}";
            preset.SelectedIndex=1;save.PerformClick();
            Check(File.Exists(path)&&VoiceConfig.Parse(ConfigStore.Read(path)).Pitch==6,"UI save high");
            disable.PerformClick();Check(!VoiceConfig.Parse(ConfigStore.Read(path)).Enabled,"UI disable");
            SelectTarget(path,false);Check(pitch.Value==6&&gain.Value==65,"UI reload");
            preset.SelectedIndex=0;save.PerformClick();Check(VoiceConfig.Parse(ConfigStore.Read(path)).Enabled&&VoiceConfig.Parse(ConfigStore.Read(path)).Pitch==-5,"UI enable");
            Application.DoEvents();
            using(var bitmap=new Bitmap(Width,Height)){DrawToBitmap(bitmap,new Rectangle(0,0,Width,Height));bitmap.Save(screenshot);}
        }
        internal static void Check(bool ok,string message){if(!ok)throw new Exception("TEST_FAIL: "+message);}
    }
    static class Program {
        static void ExpectFailure(Action action){bool failed=false;try{action();}catch(IOException){failed=true;}catch(InvalidDataException){failed=true;}Controller.Check(failed,"expected failure");}
        static void SelfTest(string root){
            var c=new VoiceConfig{Guid="{12345678-ABCD-4321-ABCD-1234567890AB}"};
            string expected=c.Render();
            Controller.Check(expected.Contains("Pitch 0.29166667 Formant 0.25 Gain 0.65 Effect 0"),"normalization");
            Controller.Check(VoiceConfig.Parse(expected).Enabled,"active parse");
            c.Enabled=false;Controller.Check(!VoiceConfig.Parse(c.Render()).Enabled,"disabled parse");c.Enabled=true;
            ExpectFailure(delegate{VoiceConfig.Parse(expected+"Preamp: 10 dB\n");});
            ExpectFailure(delegate{VoiceConfig.Parse(expected.Replace("Effect 0","Effect 1"));});
            ExpectFailure(delegate{VoiceConfig.Parse(expected.Replace("capture","post-mix"));});
            ExpectFailure(delegate{VoiceConfig.Parse(expected.Replace("0.65","1.01"));});
            string path=Path.Combine(root,"voxforge-mic.txt");
            ConfigStore.Write(path,null,c);Controller.Check(ConfigStore.Read(path)==expected,"create");
            ExpectFailure(delegate{ConfigStore.Write(path,null,c);});
            c.Pitch=6;
            string backup=ConfigStore.Write(path,expected,c);
            Controller.Check(File.ReadAllText(backup)==expected&&VoiceConfig.Parse(ConfigStore.Read(path)).Pitch==6,"replace backup");
            ExpectFailure(delegate{ConfigStore.Write(path,expected,c);});
            string foreign=Path.Combine(root,"foreign");Directory.CreateDirectory(foreign);
            string other=Path.Combine(foreign,"voxforge-mic.txt");File.WriteAllText(other,"Preamp: 10 dB");
            ExpectFailure(delegate{ConfigStore.Write(other,"Preamp: 10 dB",c);});
            Controller.Check(File.ReadAllText(other)=="Preamp: 10 dB","foreign preserved");
            ExpectFailure(delegate{ConfigStore.Write(Path.Combine(root,"config.txt"),null,c);});
            string ui=Path.Combine(root,"ui");Directory.CreateDirectory(ui);
            using(var form=new Controller()){
                form.Show();Application.DoEvents();
                form.ExerciseUi(Path.Combine(ui,"voxforge-mic.txt"),Path.Combine(root,"controller.png"));
                form.Close();
            }
        }
        [STAThread] static int Main(string[] args){
            Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
            if(args.Length==2&&args[0]=="--selftest"&&Environment.GetEnvironmentVariable("GITHUB_ACTIONS")=="true"){
                string root=Path.GetFullPath(args[1]);
                try{if(Directory.Exists(root))return 2;Directory.CreateDirectory(root);
                    SelfTest(root);File.WriteAllText(Path.Combine(root,"result.txt"),"MIC_CONTROLLER_SELFTEST_PASS");return 0;
                }catch(Exception e){File.WriteAllText(Path.Combine(root,"result.txt"),e.ToString());return 1;}
            }
            if(args.Length!=0)return 2;
            Application.Run(new Controller());return 0;
        }
    }
}
