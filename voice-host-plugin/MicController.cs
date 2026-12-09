// Portable Windows Forms controller. No audio capture, registry writes,
// driver install or unconfirmed root configuration changes.
using System;
using System.Drawing;
using System.Diagnostics;
using System.Collections.Generic;
using Microsoft.Win32;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;

namespace VoxForgeMic {
    sealed class VoiceConfig {
        internal string Guid;
        internal int Channels=1,Effect=0;
        internal decimal Pitch=-5,Formant=-3,Gain=65;
        internal bool Enabled=true;
        const string Header="# VoxForge Voice Preview - capture only";
        static readonly CultureInfo Inv=CultureInfo.InvariantCulture;
        static readonly Regex Pattern=new Regex(
            @"\A# VoxForge Voice Preview - capture only\nIf: stage == ""capture"" and tolower\(deviceGuid\) == ""(?<guid>\{[0-9a-fA-F-]{36}\})""\n  VSTPlugin: Library ""VoxForge(?<kind>Mono|Stereo)-vst2\.dll"" Pitch (?<p>[0-9]+(?:\.[0-9]{1,8})?) Formant (?<f>[0-9]+(?:\.[0-9]{1,8})?) Gain (?<g>[0-9]+(?:\.[0-9]{1,8})?) Effect (?<e>[0-9]+(?:\.[0-9]{1,8})?)\nEndIf:\n?\z",
            RegexOptions.CultureInvariant,TimeSpan.FromMilliseconds(100));
        // Disabled block uses exactly the same scope with every active line commented.
        internal string Render(){
            System.Guid g;
            if(!System.Guid.TryParseExact(Guid,"B",out g)||g==System.Guid.Empty||Channels<1||Channels>2||
                Pitch< -12||Pitch>12||Formant< -6||Formant>6||Gain<0||Gain>100||Effect<0||Effect>12)
                throw new InvalidDataException("Проверьте GUID, каналы и параметры голоса.");
            string prefix=Enabled?"":"# ";
            return Header+"\r\n"+prefix+"If: stage == \"capture\" and tolower(deviceGuid) == \""+g.ToString("B")+"\"\r\n"+
                prefix+"  VSTPlugin: Library \"VoxForge"+(Channels==1?"Mono":"Stereo")+"-vst2.dll\" Pitch "+Norm((Pitch+12)/24)+
                " Formant "+Norm((Formant+6)/12)+" Gain "+Norm(Gain/100)+" Effect "+Norm(Effect/12M)+"\r\n"+prefix+"EndIf:\r\n";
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
            decimal effect=Number(m.Groups["e"])*12;
            int effectId=(int)Math.Round(effect);
            if(Math.Abs(effect-effectId)>.000001M)throw new InvalidDataException("Неизвестный звуковой эффект.");
            return new VoiceConfig{Guid=guid.ToString("B"),Channels=m.Groups["kind"].Value=="Mono"?1:2,Effect=effectId,
                Pitch=Math.Round(Number(m.Groups["p"])*24-12,2),
                Formant=Math.Round(Number(m.Groups["f"])*12-6,2),
                Gain=Math.Round(Number(m.Groups["g"])*100,2),Enabled=enabled};
        }
    }

    static class ConfigStore {
        internal static string CheckPath(string path){return CheckLocalPath(path,"voxforge-mic.txt");}
        internal static string CheckLocalPath(string path,string filename){
            string full=Path.GetFullPath(path);
            if(!String.Equals(Path.GetFileName(full),filename,StringComparison.OrdinalIgnoreCase)||
                full.Length>240||full.Length<4||full[1]!=':'||full[2]!='\\'||full.Substring(2).Contains(":")||
                new DriveInfo(Path.GetPathRoot(full)).DriveType!=DriveType.Fixed)
                throw new IOException("Разрешён только ожидаемый файл на локальном диске.");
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
                var old=VoiceConfig.Parse(expected);
                var next=VoiceConfig.Parse(desired);
                if(old.Enabled&&(old.Guid!=next.Guid||old.Channels!=next.Channels))
                    throw new IOException("Сначала отключите прежний микрофон, затем выберите новый.");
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

    sealed class MicChoice {
        internal string Guid,Name;
        internal int Rate,Channels;
        internal bool ApoDeclared,EnhancementsDisabled;
        internal bool Supported {get{return Channels>=1&&Channels<=2&&Array.IndexOf(new[]{16000,24000,32000,44100,48000,88200,96000},Rate)>=0;}}
        public override string ToString(){
            return Name+" — "+(Rate>0?Rate+" Гц / "+Channels+" кан.":"формат неизвестен")+
                (Supported?"":" (не подтверждён)")+(ApoDeclared?"":" · APO не найден")+
                (EnhancementsDisabled?" · эффекты отключены":"");
        }
    }
    static class MicInventory {
        const string PreMix="{eacd2258-fcac-4ff4-b36d-419e924a6d79}";
        internal static bool ReadFormat(byte[] b,out int rate,out int channels){
            rate=channels=0;
            if(b==null||b.Length<26||b.Length>4096)return false;
            int tag=BitConverter.ToUInt16(b,8),ch=BitConverter.ToUInt16(b,10);
            uint sr=BitConverter.ToUInt32(b,12),avg=BitConverter.ToUInt32(b,16);
            int align=BitConverter.ToUInt16(b,20),bits=BitConverter.ToUInt16(b,22),extra=BitConverter.ToUInt16(b,24);
            if((tag!=1&&tag!=3&&tag!=65534)||ch<1||ch>32||sr<8000||sr>384000||
               (bits!=8&&bits!=16&&bits!=24&&bits!=32&&bits!=64)||align!=ch*bits/8||
               avg!=sr*(uint)align||b.Length<26+extra)return false;
            if(tag==65534){
                if(extra<22)return false;
                int valid=BitConverter.ToUInt16(b,26);
                byte[] sub=new byte[16];Array.Copy(b,32,sub,0,16);
                string id=new Guid(sub).ToString();
                if(valid<1||valid>bits||(id!="00000001-0000-0010-8000-00aa00389b71"&&id!="00000003-0000-0010-8000-00aa00389b71"))return false;
            }
            rate=(int)sr;channels=ch;return true;
        }
        static string Name(object value){
            string s=Convert.ToString(value,CultureInfo.InvariantCulture);
            s=Regex.Replace(s??"","[\\x00-\\x1f\\x7f\\u202a-\\u202e\\u2066-\\u2069]"," ").Trim();
            return s.Length>100?s.Substring(0,100):s;
        }
        static bool HasApo(RegistryKey fx){
            if(fx==null)return false;
            foreach(int n in new[]{1,5,13}){
                object value=fx.GetValue("{d04e05a6-594b-4fb6-a80d-01af5eed7d1d},"+n);
                string[] many=value as string[];
                if(many==null)many=new[]{value as string};
                foreach(string s in many)if(String.Equals(s,PreMix,StringComparison.OrdinalIgnoreCase))return true;
            }
            return false;
        }
        internal static List<MicChoice> Read(){
            var rows=new List<MicChoice>();
            using(var baseKey=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
            using(var capture=baseKey.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture",false)){
                if(capture==null)return rows;
                string[] names=capture.GetSubKeyNames();
                if(names.Length>4096)throw new IOException("Слишком много устройств.");
                foreach(string name in names){
                    Guid g;if(!Guid.TryParseExact(name,"B",out g)||g==Guid.Empty)continue;
                    using(var dev=capture.OpenSubKey(name,false)){
                        if(dev==null||!Object.Equals(dev.GetValue("DeviceState"),1))continue;
                        using(var props=dev.OpenSubKey("Properties",false))
                        using(var fx=dev.OpenSubKey("FxProperties",false)){
                            var row=new MicChoice{Guid=g.ToString("B"),Name="Микрофон"};
                            if(props!=null){
                                string label=Name(props.GetValue("{a45c254e-df1c-4efd-8020-67d146a850e0},2"));
                                string driver=Name(props.GetValue("{b3f8fa53-0004-438e-9003-51a46e139bfc},6"));
                                if(label.Length>0)row.Name=label;
                                if(driver.Length>0)row.Name+=" / "+driver;
                                ReadFormat(props.GetValue("{f19f064d-082c-4e27-bc73-6882a1bb8e4c},0") as byte[],out row.Rate,out row.Channels);
                            }
                            row.ApoDeclared=HasApo(fx);
                            row.EnhancementsDisabled=fx!=null&&!Object.Equals(fx.GetValue("{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},5",0),0);
                            rows.Add(row);
                        }
                    }
                }
            }
            return rows;
        }
        internal static string InstallCandidate(){
            using(var root=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
            using(var key=root.OpenSubKey(@"SOFTWARE\EqualizerAPO",false)){
                string path=key==null?null:key.GetValue("InstallPath") as string;
                if(String.IsNullOrEmpty(path)||path.Length<3||path[1]!=':'||path[2]!='\\')throw new IOException("Equalizer APO не найден.");
                string bench=ConfigStore.CheckLocalPath(Path.Combine(path,"Benchmark.exe"),"Benchmark.exe");
                if(!File.Exists(bench))throw new IOException("Папка Equalizer APO не подтверждена.");
                return Path.Combine(path,"VSTPlugins");
            }
        }
        internal static string ConfigCandidate(){
            using(var root=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
            using(var key=root.OpenSubKey(@"SOFTWARE\EqualizerAPO",false)){
                string path=key==null?null:key.GetValue("ConfigPath") as string;
                if(String.IsNullOrEmpty(path)||path.Length<3||path[1]!=':'||path[2]!='\\')
                    throw new IOException("Папка Equalizer APO не найдена. Выберите файл вручную.");
                return ConfigStore.CheckPath(Path.Combine(path,"voxforge-mic.txt"));
            }
        }
    }

    sealed class Controller:Form {
        readonly TextBox guid=new TextBox(),location=new TextBox();
        readonly ComboBox channels=new ComboBox(),preset=new ComboBox(),devices=new ComboBox(),effects=new ComboBox();
        readonly NumericUpDown pitch=Number(-12,12,-5),formant=Number(-6,6,-3),gain=Number(0,100,65);
        readonly Label status=new Label();
        readonly Button save=new Button(),disable=new Button(),undo=new Button(),listen=new Button();
        readonly CheckBox communicationMode=new CheckBox{Text="Проверять в режиме связи Windows (Communications)",Checked=true,AutoSize=true};
        Process audition;
        readonly System.Windows.Forms.Timer auditionTimer=new System.Windows.Forms.Timer{Interval=300};
        string target,expected,previous;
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
            Text="VoxForge — управление микрофоном (Preview 0.2.4)";
            AutoScaleMode=AutoScaleMode.Dpi;Font=new Font("Segoe UI",10);
            StartPosition=FormStartPosition.CenterScreen;ClientSize=new Size(760,700);MinimumSize=new Size(570,520);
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
            fileButtons.Controls.Add(ButtonFor("Найти файл APO",delegate{
                try{
                    string path=MicInventory.ConfigCandidate();
                    if(MessageBox.Show(this,path+"\r\nОткрыть или подготовить этот отдельный файл?","VoxForge",MessageBoxButtons.OKCancel)!=DialogResult.OK)return;
                    SelectTarget(path,!File.Exists(path));
                }catch(Exception e){status.Text=e.Message;}
            }));
            Full(fileButtons);
            var connection=new FlowLayoutPanel{AutoSize=true,WrapContents=true};
            connection.Controls.Add(ButtonFor("Подготовить микрофон",delegate{PrepareMic();}));
            connection.Controls.Add(ButtonFor("Копировать DLL в APO",delegate{
                try{
                    RequireAuditionIdle();
                    string dir=MicInventory.InstallCandidate();
                    if(MessageBox.Show(this,"Скопировать две DLL из этого комплекта в "+dir+"? Существующие другие версии не заменяются.","VoxForge",MessageBoxButtons.OKCancel)!=DialogResult.OK)return;
                    SetupLink.CopyPlugins(AppDomain.CurrentDomain.BaseDirectory,dir,PackageHashes.Expected);
                    status.Text="DLL проверены по хешам. Регистрация APO не изменена.";
                }catch(Exception e){status.Text=e.Message+" При отказе доступа используйте обычные права доступа Windows, не отключайте защиту.";}
            }));
            connection.Controls.Add(ButtonFor("Подключить файл к APO",delegate{Link(true);}));
            connection.Controls.Add(ButtonFor("Удалить подключение",delegate{Link(false);}));
            Full(connection);
            devices.DropDownStyle=ComboBoxStyle.DropDownList;devices.DropDownWidth=650;
            Row("Микрофон Windows",devices);
            Full(ButtonFor("Обновить список микрофонов",delegate{
                try{LoadDevices(MicInventory.Read());status.Text="Найдено активных микрофонов: "+devices.Items.Count+". Выберите нужный. Это снимок настроек, не проверка записи.";}
                catch(Exception e){status.Text=e.Message;}
            }));
            devices.SelectedIndexChanged+=delegate{if(!loading&&devices.SelectedItem is MicChoice)ChooseMic((MicChoice)devices.SelectedItem);};
            guid.MaxLength=38;Row("GUID микрофона",guid);
            channels.DropDownStyle=ComboBoxStyle.DropDownList;channels.Items.AddRange(new object[]{"Моно","Стерео"});channels.SelectedIndex=0;
            Row("Каналы",channels);
            preset.DropDownStyle=ComboBoxStyle.DropDownList;preset.Items.AddRange(new object[]{"Глубокий голос","Высокий голос","Лёгкое изменение","Свои настройки"});
            preset.SelectedIndex=0;Row("Пресет",preset);
            Row("Высота, полутоны",pitch);Row("Тембр, полутоны",formant);Row("Громкость, %",gain);
            effects.DropDownStyle=ComboBoxStyle.DropDownList;effects.Items.AddRange(new object[]{"Без эффекта","Робот","Радио","8-бит","Тремоло","Перегруз","Призрак","Бархат","Эхо","Комната","Шлем","Металл","Хрипотца"});effects.SelectedIndex=0;Row("Звуковой эффект",effects);
            preset.SelectedIndexChanged+=delegate{
                if(loading||preset.SelectedIndex==3)return;
                loading=true;try{
                    decimal[,] values={{-5,-3,65},{6,-3,65},{-2,-1,65}};
                    int i=preset.SelectedIndex;pitch.Value=values[i,0];formant.Value=values[i,1];gain.Value=values[i,2];
                }finally{loading=false;}
            };
            foreach(var n in new[]{pitch,formant,gain})n.ValueChanged+=delegate{if(!loading)preset.SelectedIndex=3;};
            var buttons=new FlowLayoutPanel{AutoSize=true,WrapContents=true,Margin=new Padding(0,8,0,8)};
            save.Text="Сохранить / включить";disable.Text="Отключить эффект";undo.Text="Отменить последнее сохранение";
            foreach(var b in new[]{save,disable,undo}){b.AutoSize=true;b.Padding=new Padding(10,6,10,6);b.Enabled=false;buttons.Controls.Add(b);}
            Full(communicationMode);
            listen.Text="Проверить / прослушать микрофон";listen.AutoSize=true;listen.Padding=new Padding(8,4,8,4);
            listen.Click+=delegate{Listen();};Full(listen);
            auditionTimer.Tick+=delegate{PollListen();};
            FormClosing+=delegate(object sender,FormClosingEventArgs e){
                if(!StopListen()){e.Cancel=true;status.Text="Не удалось подтвердить остановку записи. Повторите остановку.";}
            };
            FormClosed+=delegate{auditionTimer.Dispose();};
            save.Click+=delegate{Save(true);};disable.Click+=delegate{Save(false);};undo.Click+=delegate{Undo();};Full(buttons);
            status.AutoSize=true;status.MaximumSize=new Size(620,0);status.Text="Выберите отдельный voxforge-mic.txt.";Full(status);
            Full(new Label{Text="Закрытие окна не отключает эффект. Сначала подключите файл через Include в Equalizer APO. Сохранение не подтверждает обработку физического микрофона.",AutoSize=true,MaximumSize=new Size(620,0),ForeColor=SystemColors.GrayText,Margin=new Padding(3,12,3,8)});
        }
        void PrepareMic(){
            try{
                RequireAuditionIdle();
                System.Guid selected;
                if(!System.Guid.TryParseExact(guid.Text.Trim(),"B",out selected)||selected==System.Guid.Empty)
                    throw new IOException("Сначала выберите активный микрофон из списка Windows.");
                MicChoice mic=null;
                foreach(var candidate in MicInventory.Read())
                    if(String.Equals(candidate.Guid,selected.ToString("B"),StringComparison.OrdinalIgnoreCase)){
                        if(mic!=null)throw new IOException("Неоднозначный GUID микрофона.");
                        mic=candidate;
                    }
                if(mic==null||!mic.Supported)throw new IOException("Выбранный микрофон отсутствует или формат не поддерживается.");
                if(channels.SelectedIndex+1!=mic.Channels)throw new IOException("Число каналов не соответствует выбранному микрофону.");
                if(mic.EnhancementsDisabled)throw new IOException("Улучшения аудио выключены. Проверьте настройки Windows.");
                string fragment=MicInventory.ConfigCandidate(),vst=MicInventory.InstallCandidate();
                string msg="Микрофон: "+mic.Name+"\r\n"+fragment+"\r\nDLL: "+vst+
                    "\r\nБудут скопированы DLL, подготовлен выключенный профиль и добавлен отдельный блок config.txt с резервной копией. Другие версии DLL не заменяются."+
                    (mic.ApoDeclared?"":"\r\nРегистрация APO для этого микрофона не подтверждена. Сначала настройте устройство в Device Selector.")+
                    "\r\nПродолжить?";
                if(MessageBox.Show(this,msg,"VoxForge",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return;
                var config=new VoiceConfig{Guid=mic.Guid,Channels=mic.Channels,Pitch=pitch.Value,Formant=formant.Value,Gain=gain.Value,Effect=effects.SelectedIndex,Enabled=false};
                // Recheck chosen endpoint just before the transaction.
                MicChoice current=null;
                foreach(var candidate in MicInventory.Read())if(candidate.Guid==mic.Guid)current=candidate;
                if(current==null||!current.Supported||current.Rate!=mic.Rate||current.Channels!=mic.Channels||current.EnhancementsDisabled)
                    throw new IOException("Микрофон изменился. Повторите выбор.");
                string backup=SetupLink.Prepare(AppDomain.CurrentDomain.BaseDirectory,vst,fragment,config,PackageHashes.Expected);
                SelectTarget(fragment,false);
                status.Text="Подготовлено. Эффект выключен; нажмите «Сохранить / включить», затем прослушайте микрофон."+
                    (backup==null?"":" Резервная копия: "+backup);
            }catch(Exception e){status.Text="Подготовка не завершена: "+e.Message+" Некоторые DLL или выключенный профиль могли быть сохранены; повторите проверку.";}
        }
        void Link(bool attach){
            try{
                if(attach)RequireAuditionIdle();
                string fragment=MicInventory.ConfigCandidate();
                string root=Path.Combine(Path.GetDirectoryName(fragment),"config.txt");
                byte[] snapshot=SetupLink.Snapshot(root);
                byte[] planned=SetupLink.Plan(snapshot,attach,Path.GetDirectoryName(root));
                if(Object.ReferenceEquals(snapshot,planned)){status.Text="Изменение подключения не требуется.";return;}
                if(attach){
                    if(!File.Exists(fragment)||VoiceConfig.Parse(ConfigStore.Read(fragment)).Enabled)
                        throw new IOException("Сначала сохраните отдельный файл VoxForge и отключите эффект.");
                }
                string action=attach?"Добавить в конец config.txt блок подключения VoxForge?":"Удалить только точный блок подключения VoxForge из конца config.txt?";
                if(MessageBox.Show(this,action+"\r\n"+root+"\r\nИсходный файл будет сохранён в резервной копии.","VoxForge",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return;
                // Detach is a safety-off action; never block it on child failure.
                bool stopped=attach||StopListen();
                string backup=SetupLink.Change(root,snapshot,attach);
                status.Text=(attach?"Подключение записано. Включите эффект отдельно.":"Блок подключения удалён.")+" Резервная копия: "+backup+StopWarning(stopped);
            }catch(Exception e){status.Text=e.Message;}
        }
        void ReleaseListen(){
            auditionTimer.Stop();
            if(audition!=null){audition.Dispose();audition=null;}
            listen.Text="Проверить / прослушать микрофон";
        }
        void PollListen(){
            if(audition==null){auditionTimer.Stop();return;}
            try{
                if(!audition.HasExited)return;
                int result=audition.ExitCode;
                ReleaseListen();
                status.Text=result==0?"Проверка завершена. Сравните услышанный голос с исходным.":
                    result==8?"Проверка отменена до записи.":"Проверка не завершена (код "+result+").";
            }catch(Exception e){status.Text="Статус проверки неизвестен: "+e.Message;auditionTimer.Stop();}
        }
        void RequireAuditionIdle(){
            if(audition==null)return;
            if(audition.HasExited){ReleaseListen();return;}
            throw new IOException("Сначала завершите прослушивание микрофона. Отключение эффекта доступно всегда.");
        }
        static string StopWarning(bool stopped){return stopped?"":" Остановка прослушивания не подтверждена; остановите его отдельно.";}
        bool ConfirmExited(){
            try{
                if(audition!=null&&!audition.HasExited)return false;
                ReleaseListen();return true;
            }catch(InvalidOperationException){return false;}
             catch(System.ComponentModel.Win32Exception){return false;}
        }
        bool StopListen(){
            if(audition==null)return true;
            try{
                if(!audition.HasExited){
                    audition.Kill();
                    if(!audition.WaitForExit(1500))return false;
                }
                ReleaseListen();return true;
            }catch(InvalidOperationException){return ConfirmExited();}
             catch(System.ComponentModel.Win32Exception){return ConfirmExited();}
        }
        void Listen(){
            try{
                if(audition!=null&&!audition.HasExited){
                    status.Text=StopListen()?"Проверка остановлена.":"Остановка не подтверждена. Повторите попытку.";
                    return;
                }
                if(audition!=null)ReleaseListen();
                System.Guid selected;
                if(!System.Guid.TryParseExact(guid.Text.Trim(),"B",out selected)||selected==System.Guid.Empty)
                    throw new InvalidDataException("Сначала выберите микрофон или введите GUID.");
                string exe=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"VoxForge-Mic-Listen.exe");
                if(!File.Exists(exe))throw new IOException("Диагностический EXE отсутствует в комплекте.");
                audition=Process.Start(new ProcessStartInfo{FileName=exe,Arguments="--listen "+selected.ToString("B")+" --confirm-capture"+(communicationMode.Checked?" --communications":""),UseShellExecute=false});
                if(audition==null)throw new IOException("Не удалось запустить проверку.");
                listen.Text="Остановить проверку";
                auditionTimer.Start();
            }catch(Exception e){status.Text=e.Message;}
        }
        internal void LoadDevices(List<MicChoice> choices){
            loading=true;try{
                devices.Items.Clear();foreach(var row in choices)devices.Items.Add(row);
                devices.SelectedIndex=-1;
            }finally{loading=false;}
        }
        void ChooseMic(MicChoice mic){
            if(!mic.Supported){status.Text="Формат этого микрофона не поддержан или неизвестен. GUID не изменён.";return;}
            guid.Text=mic.Guid;channels.SelectedIndex=mic.Channels-1;
            status.Text="Выбран "+mic.Name+". "+(mic.ApoDeclared&&!mic.EnhancementsDisabled?
                "APO указан в настройках.":"Проверьте подключение APO и улучшения звука.")+" Реальная обработка не подтверждена.";
        }
        void Choose(bool create){
            try{
                using(FileDialog dialog=create?(FileDialog)new SaveFileDialog():new OpenFileDialog()){
                    dialog.Filter="VoxForge config (voxforge-mic.txt)|voxforge-mic.txt";dialog.FileName="voxforge-mic.txt";dialog.RestoreDirectory=true;
                    if(dialog.ShowDialog(this)!=DialogResult.OK)return;
                    SelectTarget(dialog.FileName,create);
                }
            }catch(Exception e){save.Enabled=false;disable.Enabled=false;undo.Enabled=false;status.Text=e.Message+" Откройте нужный файл заново.";}
        }
        internal void SelectTarget(string path,bool create){
            string candidate=ConfigStore.CheckPath(path),snapshot=null;
            VoiceConfig config=null;
            if(create){if(File.Exists(candidate))throw new IOException("Файл существует — используйте «Открыть файл».");}
            else{snapshot=ConfigStore.Read(candidate);config=VoiceConfig.Parse(snapshot);}
            target=candidate;expected=snapshot;previous=null;undo.Enabled=false;location.Text=target;
            if(config!=null){
                loading=true;try{guid.Text=config.Guid;channels.SelectedIndex=config.Channels-1;
                    pitch.Value=config.Pitch;formant.Value=config.Formant;gain.Value=config.Gain;effects.SelectedIndex=config.Effect;preset.SelectedIndex=3;
                }finally{loading=false;}
            }
            save.Enabled=true;disable.Enabled=expected!=null;
            status.Text=config==null?"Новый файл. Запись произойдёт только по кнопке сохранения.":
                (config.Enabled?"В файле эффект включён.":"В файле эффект выключен.")+" Состояние микрофона не проверено.";
        }
        void Save(bool enabled){
            try{
                if(enabled)RequireAuditionIdle();
                // Disable the persisted effect even if unsaved GUID/parameters are invalid.
                var config=enabled?new VoiceConfig{Guid=guid.Text.Trim(),Channels=channels.SelectedIndex+1,
                    Pitch=pitch.Value,Formant=formant.Value,Gain=gain.Value,Effect=effects.SelectedIndex,Enabled=true}:VoiceConfig.Parse(expected);
                config.Enabled=enabled;
                if(expected!=null&&ConfigStore.Read(target)!=expected)throw new IOException("Файл изменился. Откройте его заново.");
                bool stopped=enabled||StopListen();
                if(expected==config.Render()){status.Text="Файл уже содержит эти настройки. Состояние микрофона не проверено."+StopWarning(stopped);return;}
                string old=expected;
                ConfigStore.Write(target,expected,config);
                expected=ConfigStore.Read(target);previous=old;undo.Enabled=previous!=null;disable.Enabled=true;
                status.Text=(enabled?"Настройки эффекта сохранены.":"Эффект отключён в файле.")+
                    " Проверьте микрофон в приложении. Предыдущий файл сохранён при обновлении."+StopWarning(stopped);
            }catch(Exception e){status.Text="Не удалось сохранить: "+e.Message;}
        }
        void Undo(){
            try{
                if(previous==null)return;
                RequireAuditionIdle();
                string restore=previous;
                ConfigStore.Write(target,expected,VoiceConfig.Parse(restore));
                SelectTarget(target,false);
                status.Text="Предыдущее состояние восстановлено. Проверьте микрофон.";
            }catch(Exception e){status.Text="Восстановление не выполнено: "+e.Message;}
        }
        internal void ExerciseUi(string path,string screenshot){
            SelectTarget(path,true);guid.Text="{12345678-abcd-4321-abcd-1234567890ab}";
            preset.SelectedIndex=1;save.PerformClick();
            Check(File.Exists(path)&&VoiceConfig.Parse(ConfigStore.Read(path)).Pitch==6,"UI save high");
            guid.Text="invalid unsaved";disable.PerformClick();Check(!VoiceConfig.Parse(ConfigStore.Read(path)).Enabled,"UI disable ignores invalid draft");
            undo.PerformClick();Check(VoiceConfig.Parse(ConfigStore.Read(path)).Enabled,"UI undo");
            disable.PerformClick();Check(!VoiceConfig.Parse(ConfigStore.Read(path)).Enabled,"UI disable again");
            SelectTarget(path,false);Check(pitch.Value==6&&gain.Value==65,"UI reload");
            preset.SelectedIndex=0;save.PerformClick();Check(VoiceConfig.Parse(ConfigStore.Read(path)).Enabled&&VoiceConfig.Parse(ConfigStore.Read(path)).Pitch==-5,"UI enable");
            LoadDevices(new List<MicChoice>{
                new MicChoice{Guid="{22345678-abcd-4321-abcd-1234567890ab}",Name="Unsupported QA",Rate=22050,Channels=1},
                new MicChoice{Guid="{32345678-abcd-4321-abcd-1234567890ab}",Name="USB QA",Rate=44100,Channels=2,ApoDeclared=true}
            });
            string oldGuid=guid.Text;devices.SelectedIndex=0;Check(guid.Text==oldGuid,"unsupported choice unchanged");
            devices.SelectedIndex=1;Check(channels.SelectedIndex==1&&guid.Text.StartsWith("{32345678"),"supported choice");
            string beforeSwitch=ConfigStore.Read(path);
            effects.SelectedIndex=11;save.PerformClick();
            Check(ConfigStore.Read(path)==beforeSwitch,"active microphone switch refused");
            disable.PerformClick();
            Check(!VoiceConfig.Parse(ConfigStore.Read(path)).Enabled&&VoiceConfig.Parse(ConfigStore.Read(path)).Guid==oldGuid,"old microphone disabled");
            save.PerformClick();Check(VoiceConfig.Parse(ConfigStore.Read(path)).Channels==2&&VoiceConfig.Parse(ConfigStore.Read(path)).Effect==11,"device and effect saved after disable");
            SelectTarget(path,false);Check(effects.SelectedIndex==11,"effect restored");
            disable.PerformClick();Check(!VoiceConfig.Parse(ConfigStore.Read(path)).Enabled&&VoiceConfig.Parse(ConfigStore.Read(path)).Effect==11,"effect retained on disable");
            undo.PerformClick();Check(VoiceConfig.Parse(ConfigStore.Read(path)).Enabled&&effects.SelectedIndex==11,"effect restored on undo");
            // Exercise the real child process ownership without any recording.
            audition=Process.Start(new ProcessStartInfo{FileName=Path.Combine(Environment.SystemDirectory,"ping.exe"),Arguments="-n 15 127.0.0.1",UseShellExecute=false,CreateNoWindow=true});
            Check(audition!=null&&!audition.HasExited,"QA child running");
            auditionTimer.Start();
            string activeBeforeTest=ConfigStore.Read(path);
            pitch.Value=1;save.PerformClick();
            Check(ConfigStore.Read(path)==activeBeforeTest&&audition!=null,"enable refused during audition");
            Check(status.Text.Contains("Сначала завершите прослушивание"),"audition conflict explained");
            // Prepare/attach are refused before registry inspection or dialogs.
            PrepareMic();Check(status.Text.Contains("Сначала завершите прослушивание"),"prepare refused during audition");
            Link(true);Check(status.Text.Contains("Сначала завершите прослушивание"),"attach refused during audition");
            disable.PerformClick();
            Check(!VoiceConfig.Parse(ConfigStore.Read(path)).Enabled&&audition==null&&!auditionTimer.Enabled,"disable stops audition");
            undo.PerformClick();Check(ConfigStore.Read(path)==activeBeforeTest,"undo restored after audition ended");
            // A process that already exited must also release ownership.
            audition=Process.Start(new ProcessStartInfo{FileName=Path.Combine(Environment.SystemDirectory,"cmd.exe"),Arguments="/d /c exit 0",UseShellExecute=false,CreateNoWindow=true});
            Check(audition!=null&&audition.WaitForExit(3000),"QA child exited");
            auditionTimer.Start();RequireAuditionIdle();Check(audition==null&&!auditionTimer.Enabled,"exited child released");
            Check(StopListen(),"idempotent child stop");
            Application.DoEvents();
            using(var bitmap=new Bitmap(Width,Height)){DrawToBitmap(bitmap,new Rectangle(0,0,Width,Height));bitmap.Save(screenshot);}
        }
        internal static void Check(bool ok,string message){if(!ok)throw new Exception("TEST_FAIL: "+message);}
    }
    static class Program {
        static void ExpectFailure(Action action){bool failed=false;try{action();}catch(IOException){failed=true;}catch(InvalidDataException){failed=true;}Controller.Check(failed,"expected failure");}
        static void SelfTest(string root){
            int rate,ch;byte[] blob=new byte[26];
            BitConverter.GetBytes((ushort)1).CopyTo(blob,8);BitConverter.GetBytes((ushort)2).CopyTo(blob,10);
            BitConverter.GetBytes((uint)44100).CopyTo(blob,12);BitConverter.GetBytes((uint)176400).CopyTo(blob,16);
            BitConverter.GetBytes((ushort)4).CopyTo(blob,20);BitConverter.GetBytes((ushort)16).CopyTo(blob,22);
            Controller.Check(MicInventory.ReadFormat(blob,out rate,out ch)&&rate==44100&&ch==2,"format fixture");
            for(int i=0;i<26;i++){byte[] shortBlob=new byte[i];Array.Copy(blob,shortBlob,i);Controller.Check(!MicInventory.ReadFormat(shortBlob,out rate,out ch),"truncated format");}
            MicInventory.Read(); // actual read-only Windows registry, no device names logged
            SetupLink.SelfTest(root);
            var c=new VoiceConfig{Guid="{12345678-ABCD-4321-ABCD-1234567890AB}"};
            string expected=c.Render();
            Controller.Check(expected.Contains("Pitch 0.29166667 Formant 0.25 Gain 0.65 Effect 0"),"normalization");
            Controller.Check(VoiceConfig.Parse(expected).Enabled,"active parse");
            c.Enabled=false;Controller.Check(!VoiceConfig.Parse(c.Render()).Enabled,"disabled parse");c.Enabled=true;
            ExpectFailure(delegate{VoiceConfig.Parse(expected+"Preamp: 10 dB\n");});
            ExpectFailure(delegate{VoiceConfig.Parse(expected.Replace("Effect 0","Effect 0.1"));});
            ExpectFailure(delegate{VoiceConfig.Parse(expected.Replace("Effect 0","Effect 1.01"));});
            for(int i=0;i<=12;i++){c.Effect=i;Controller.Check(VoiceConfig.Parse(c.Render()).Effect==i,"effect round trip");c.Enabled=false;Controller.Check(VoiceConfig.Parse(c.Render()).Effect==i&&!VoiceConfig.Parse(c.Render()).Enabled,"disabled effect round trip");c.Enabled=true;}c.Effect=0;
            ExpectFailure(delegate{VoiceConfig.Parse(expected.Replace("capture","post-mix"));});
            ExpectFailure(delegate{VoiceConfig.Parse(expected.Replace("0.65","1.01"));});
            string path=Path.Combine(root,"voxforge-mic.txt");
            ConfigStore.Write(path,null,c);Controller.Check(ConfigStore.Read(path)==expected,"create");
            ExpectFailure(delegate{ConfigStore.Write(path,null,c);});
            c.Pitch=6;
            string backup=ConfigStore.Write(path,expected,c);
            Controller.Check(File.ReadAllText(backup)==expected&&VoiceConfig.Parse(ConfigStore.Read(path)).Pitch==6,"replace backup");
            ExpectFailure(delegate{ConfigStore.Write(path,expected,c);});
            string activeSnapshot=ConfigStore.Read(path);var retarget=VoiceConfig.Parse(activeSnapshot);retarget.Guid="{92345678-abcd-4321-abcd-1234567890ab}";
            ExpectFailure(delegate{ConfigStore.Write(path,activeSnapshot,retarget);});
            retarget=VoiceConfig.Parse(activeSnapshot);retarget.Channels=2;
            ExpectFailure(delegate{ConfigStore.Write(path,activeSnapshot,retarget);});
            Controller.Check(ConfigStore.Read(path)==activeSnapshot,"active target and channels preserved");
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
