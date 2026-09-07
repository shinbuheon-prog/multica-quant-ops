/**
 * ARK 포트폴리오 빌더 v2 — 미국주식 GAS
 * 생성일: 2026-06-12 (Cowork) | 데이터 출처: ark-funds.com 공식 Holdings PDF
 * 데이터 기준일: ARKK/ARKW/ARKG/ARKF/ARKQ 06/11/2026, ARKVX 05/31/2026
 *
 * v2 추가 기능 (주간 갱신 워크플로):
 *  - ARK_스냅샷(숨김 탭): 실행 시점의 비중을 저장 → 다음 실행 때 비교 기준
 *  - ARK_변동 탭: 직전 스냅샷 대비 신규 편입 / 제외 / 비중 증감(±0.05%p 이상)
 *  - 펀드별 탭·ARK_요약에 Δ(%p) 컬럼 추가
 *
 * 사용법:
 *  1. Apps Script에 전체 붙여넣기 (자동 번역 주의: 메모장에서 복사)
 *  2. buildArkTabs 실행
 *  3. 첫 실행은 비교 기준이 없어 Δ가 비어 있음. 스냅샷만 저장됨.
 *  4. 다음 주 새 Holdings PDF로 재생성한 스크립트로 교체 → 재실행하면 변동 표시
 */

const ARK_FUND_ORDER = ["ARKK","ARKW","ARKG","ARKF","ARKQ","ARKVX"];
const ARK_SNAP_SHEET = "ARK_스냅샷";

const ARK_DATA = {"ARKK":{"fullName":"ARK Innovation ETF","asOf":"06/11/2026","holdings":[[1,"TESLA INC","TSLA","88160R101",1786141,681573544.19,10.15],[2,"TEMPUS AI INC-CL A","TEM","88023B103",7186646,355595244.08,5.29],[3,"ROBINHOOD MARKETS INC - A","HOOD","770700102",3842276,331818955.36,4.94],[4,"CRISPR THERAPEUTICS AG","CRSP","H17182108",6661973,329367945.12,4.9],[5,"ADVANCED MICRO DEVICES","AMD","007903107",689280,311830272.0,4.64],[6,"SHOPIFY INC - CLASS A","SHOP","82509L107",2788313,301695466.6,4.49],[7,"ROKU INC","ROKU","77543R102",2421406,283159217.64,4.22],[8,"COINBASE GLOBAL INC -CLASS A","COIN","19260Q107",1609761,247854901.17,3.69],[9,"CIRCLE INTERNET GROUP INC","CRCL","172573107",3111264,245572067.52,3.66],[10,"TWIST BIOSCIENCE CORP","TWST","90184D100",3272358,221767701.66,3.3],[11,"BEAM THERAPEUTICS INC","BEAM","07373V105",7191324,212072144.76,3.16],[12,"10X GENOMICS INC-CLASS A","TXG","88025U109",7058781,205481114.91,3.06],[13,"PALANTIR TECHNOLOGIES INC-A","PLTR","69608A108",1576609,205290257.89,3.06],[14,"OPENAI GROUP PBC SERIES C","PPOPENAIC","",254476,174999811.56,2.61],[15,"AMAZON.COM INC","AMZN","023135106",732710,174384980.0,2.6],[16,"ROBLOX CORP -CLASS A","RBLX","771049103",4135188,171610302.0,2.56],[17,"COREWEAVE INC-CL A","CRWV","21873S108",1706698,163177395.78,2.43],[18,"INTELLIA THERAPEUTICS INC","NTLA","45826J105",11593770,141443994.0,2.11],[19,"ALPHABET INC-CL C","GOOG","02079K107",372180,131498637.6,1.96],[20,"BULLISH","BLSH","G16910120",4606205,120221950.5,1.79],[21,"NVIDIA CORP","NVDA","67066G104",586168,117479790.56,1.75],[22,"ILLUMINA INC","ILMN","452327109",663330,107771225.1,1.6],[23,"BITMINE IMMERSION TECHNOLOGI","BMNR","09175A206",6633617,103749769.88,1.54],[24,"BLOCK INC","XYZ","852234103",1524051,101547518.13,1.51],[25,"NATERA INC","NTRA","632307104",435111,94201531.5,1.4],[26,"ALIBABA GROUP HOLDING-SP ADR","BABA","01609W102",773001,88392664.35,1.32],[27,"ARCHER AVIATION INC-A","ACHR","03945R102",17137124,86542476.2,1.29],[28,"CEREBRAS SYSTEMS INC - A","CBRS","15675D103",358193,85009944.69,1.27],[29,"DEERE & CO","DE","244199105",144546,80952987.3,1.21],[30,"BROADCOM INC","AVGO","11135F101",209982,78134302.2,1.16],[31,"VERACYTE INC","VCYT","92337F107",1611364,77619403.88,1.16],[32,"RECURSION PHARMACEUTICALS-A","RXRX","75629V104",23381672,71080282.88,1.06],[33,"KRATOS DEFENSE & SECURITY","KTOS","50077B207",1286529,70527519.78,1.05],[34,"TAIWAN SEMICONDUCTOR-SP ADR","TSM","874039100",165001,67286568.77,1.0],[35,"META PLATFORMS INC-CLASS A","META","30303M102",116076,66277074.48,0.99],[36,"TERADYNE INC","TER","880770102",185790,64578746.1,0.96],[37,"GENEDX HOLDINGS CORP","WGS","81663L200",1110613,60328498.16,0.9],[38,"BWX TECHNOLOGIES INC","BWXT","05605H100",324483,59380389.0,0.88],[39,"X-ENERGY INC","XE","98386P102",2826790,50938755.8,0.76],[40,"FIGMA INC-CL A","FIG","316841105",1894356,37489305.24,0.56],[41,"SOFI TECHNOLOGIES INC","SOFI","83406F102",2350604,37304085.48,0.56],[42,"ALPHABET INC-CL A","GOOGL","02079K305",101416,36142634.08,0.54],[43,"CERUS CORP","CERS","157085101",10262315,26271526.4,0.39],[44,"PACIFIC BIOSCIENCES OF CALIF","PACB","69404D108",15687904,21492428.48,0.32],[45,"GOLDMAN FS TRSY OBLIG INST 468","","X9USDGSFT",12425601,12425600.99,0.19],[46,"BRERA HOLDINGS PLC-CL","B","G13311132",364423,1833047.69,0.03],[47,"BRERA HOLDINGS PLC WTS","BREADUMMY","",431626,1156756.88,0.02],[48,"BAIDU INC - SPON ADR","BIDU","056752108",294,34539.12,0.0]]},"ARKW":{"fullName":"ARK Next Generation Internet ETF","asOf":"06/11/2026","holdings":[[1,"TESLA INC","TSLA","88160R101",367331,140169836.29,8.72],[2,"ADVANCED MICRO DEVICES","AMD","007903107",285508,129163819.2,8.03],[3,"ROBINHOOD MARKETS INC - A","HOOD","770700102",1036210,89487095.6,5.56],[4,"ARK BITCOIN ETF HOLDCO (ARKW)","","MM0051EWE",3775474,77472348.93,4.82],[5,"SHOPIFY INC - CLASS A","SHOP","82509L107",665346,71990437.2,4.48],[6,"ROKU INC","ROKU","77543R102",565321,66108637.74,4.11],[7,"ALPHABET INC-CL C","GOOG","02079K107",179859,63547781.88,3.95],[8,"AMAZON.COM INC","AMZN","023135106",257592,61306896.0,3.81],[9,"CIRCLE INTERNET GROUP INC","CRCL","172573107",711190,56134226.7,3.49],[10,"COREWEAVE INC-CL A","CRWV","21873S108",582344,55677909.84,3.46],[11,"COINBASE GLOBAL INC -CLASS A","COIN","19260Q107",323314,49780656.58,3.1],[12,"BLOCK INC","XYZ","852234103",653131,43518118.53,2.71],[13,"OPENAI GROUP PBC SERIES C","PPOPENAIC","",62528,42999686.48,2.67],[14,"PALANTIR TECHNOLOGIES INC-A","PLTR","69608A108",330142,42987789.82,2.67],[15,"CROWDSTRIKE HOLDINGS INC - A","CRWD","22788C105",65566,42469720.84,2.64],[16,"DATADOG INC - CLASS A","DDOG","23804L103",180836,41163698.68,2.56],[17,"ROBLOX CORP -CLASS A","RBLX","771049103",952031,39509286.5,2.46],[18,"TAIWAN SEMICONDUCTOR-SP ADR","TSM","874039100",87892,35841910.67,2.23],[19,"BROADCOM INC","AVGO","11135F101",94640,35215544.0,2.19],[20,"CLOUDFLARE INC - CLASS A","NET","18915M107",156841,34453262.47,2.14],[21,"META PLATFORMS INC-CLASS A","META","30303M102",57536,32851905.28,2.04],[22,"NVIDIA CORP","NVDA","67066G104",129009,25855983.78,1.61],[23,"BULLISH","BLSH","G16910120",929202,24252172.2,1.51],[24,"BITMINE IMMERSION TECHNOLOGI","BMNR","09175A206",1526737,23878166.68,1.48],[25,"RUBRIK INC-A","RBRK","781154109",334226,23836998.32,1.48],[26,"EVERPURE INC-A","P","74624M102",331959,22085232.27,1.37],[27,"CEREBRAS SYSTEMS INC - A","CBRS","15675D103",91902,21811101.66,1.36],[28,"GENIUS SPORTS LTD","GENI","G3934V109",3145396,21388692.8,1.33],[29,"FIGMA INC-CL A","FIG","316841105",1012405,20035494.95,1.25],[30,"DRAFTKINGS INC-CL A","DKNG","26142V105",663459,19100984.61,1.19],[31,"SPOTIFY TECHNOLOGY SA","SPOT","L8681T102",38069,19152513.9,1.19],[32,"NETFLIX INC","NFLX","64110L106",230709,18918138.0,1.18],[33,"GITLAB INC-CL A","GTLB","37637K108",634217,18081526.67,1.12],[34,"TOAST INC-CLASS A","TOST","888787108",720752,17514273.6,1.09],[35,"BAIDU INC - SPON ADR","BIDU","056752108",130766,15362389.68,0.96],[36,"ALIBABA GROUP HOLDING-SP ADR","BABA","01609W102",130831,14960524.85,0.93],[37,"DOORDASH INC - A","DASH","25809K105",94674,14295774.0,0.89],[38,"MERCADOLIBRE INC","MELI","58733R102",8760,13913420.4,0.87],[39,"AIRBNB INC-CLASS A","ABNB","009066101",64384,8311974.4,0.52],[40,"3IQ ETHER STAKING ETF","ETHQ/U","BQ84B35",805379,5170533.18,0.32],[41,"ALPHABET INC-CL A","GOOGL","02079K305",12353,4402362.14,0.27],[42,"3IQ SOLANA STAKING ETF","SOLQ/U","BTRDQ40",430307,2259111.75,0.14],[43,"BRERA HOLDINGS PLC-CL","B","G13311132",144292,725788.76,0.05],[44,"GOLDMAN FS TRSY OBLIG INST 468","","X9USDGSFT",785447,785446.82,0.05],[45,"BRERA HOLDINGS PLC WTS","BREADUMMY","",139569,374045.19,0.02]]},"ARKG":{"fullName":"ARK Genomic Revolution ETF","asOf":"06/11/2026","holdings":[[1,"TWIST BIOSCIENCE CORP","TWST","90184D100",1650237,111836561.49,9.15],[2,"TEMPUS AI INC-CL A","TEM","88023B103",1988778,98404735.44,8.05],[3,"CRISPR THERAPEUTICS AG","CRSP","H17182108",1887920,93338764.8,7.63],[4,"10X GENOMICS INC-CLASS A","TXG","88025U109",2864831,83395230.41,6.82],[5,"PERSONALIS INC","PSNL","71535D106",7241722,69592948.42,5.69],[6,"ABSCI CORP","ABSI","00091E109",10752391,68600254.58,5.61],[7,"BEAM THERAPEUTICS INC","BEAM","07373V105",1985254,58545140.46,4.79],[8,"GUARDANT HEALTH INC","GH","40131M109",448080,58564056.0,4.79],[9,"ILLUMINA INC","ILMN","452327109",354835,57650042.45,4.71],[10,"NATERA INC","NTRA","632307104",237347,51385625.5,4.2],[11,"VERACYTE INC","VCYT","92337F107",866692,41748553.64,3.41],[12,"CAREDX INC","CDNA","14167L103",1696047,39789262.62,3.25],[13,"INTELLIA THERAPEUTICS INC","NTLA","45826J105",2992624,36510012.8,2.99],[14,"RECURSION PHARMACEUTICALS-A","RXRX","75629V104",11335320,34459372.8,2.82],[15,"COMPASS PATHWAYS PLC","CMPS","20451W101",2995356,33038776.68,2.7],[16,"ADAPTIVE BIOTECHNOLOGIES","ADPT","00650F109",1840538,31417983.66,2.57],[17,"SCHRODINGER INC","SDGR","80810D103",1890719,26753673.85,2.19],[18,"BUTTERFLY NETWORK INC","BFLY","124155102",4416149,23803043.11,1.95],[19,"NURIX THERAPEUTICS INC","NRIX","67080M103",1557014,23822314.2,1.95],[20,"GENEDX HOLDINGS CORP","WGS","81663L200",413785,22476801.2,1.84],[21,"IONIS PHARMACEUTICALS INC","IONS","462222100",260390,19091794.8,1.56],[22,"ARCTURUS THERAPEUTICS HOLDIN","ARCT","03969T109",2537363,17482431.07,1.43],[23,"CERUS CORP","CERS","157085101",6686126,17116482.56,1.4],[24,"ATAIBECKLEY INC","ATAI","04650F101",3958684,14963825.52,1.22],[25,"908 DEVICES INC","MASS","65443P102",1763672,14127012.72,1.16],[26,"PACIFIC BIOSCIENCES OF CALIF","PACB","69404D108",9839943,13480721.91,1.1],[27,"ELI LILLY & CO","LLY","532457108",11371,12921663.27,1.06],[28,"PRIME MEDICINE INC","PRME","74168J101",4449384,12057830.64,0.99],[29,"ALAMAR BIOSCIENCES INC","ALMR","010911105",538905,11591846.55,0.95],[30,"BIONTECH SE-ADR","BNTX","09075V102",114689,9880457.35,0.81],[31,"GENERATE BIOMEDICINES INC","GENB","370920100",454891,5986365.56,0.49],[32,"QUANTUM-SI INC","QSI","74765K105",6258183,5923370.21,0.48],[33,"GOLDMAN FS TRSY OBLIG INST 468","","X9USDGSFT",3011928,3011928.34,0.25]]},"ARKF":{"fullName":"ARK Blockchain & Fintech Innovation ETF","asOf":"06/11/2026","holdings":[[1,"SHOPIFY INC - CLASS A","SHOP","82509L107",632754,68463982.8,9.47],[2,"ARK BITCOIN ETF HOLDCO (ARKF)","","MM005473T",2096992,43021887.87,5.95],[3,"ROBINHOOD MARKETS INC - A","HOOD","770700102",469304,40529093.44,5.61],[4,"BLOCK INC","XYZ","852234103",594145,39587881.35,5.48],[5,"CIRCLE INTERNET GROUP INC","CRCL","172573107",478046,37732170.78,5.22],[6,"COINBASE GLOBAL INC -CLASS A","COIN","19260Q107",244961,37716645.17,5.22],[7,"PALANTIR TECHNOLOGIES INC-A","PLTR","69608A108",238210,31017324.1,4.29],[8,"TOAST INC-CLASS A","TOST","888787108",1204676,29273626.8,4.05],[9,"AMAZON.COM INC","AMZN","023135106",115018,27374284.0,3.79],[10,"ADVANCED MICRO DEVICES","AMD","007903107",57405,25970022.0,3.59],[11,"MERCADOLIBRE INC","MELI","58733R102",14040,22299591.6,3.08],[12,"ROKU INC","ROKU","77543R102",188837,22082598.78,3.05],[13,"OPENAI GROUP PBC SERIES C","PPOPENAIC","",31991,21999791.62,3.04],[14,"META PLATFORMS INC-CLASS A","META","30303M102",36957,21101707.86,2.92],[15,"BULLISH","BLSH","G16910120",776603,20269338.3,2.8],[16,"SOFI TECHNOLOGIES INC","SOFI","83406F102",1230658,19530542.46,2.7],[17,"NVIDIA CORP","NVDA","67066G104",90433,18124581.86,2.51],[18,"DRAFTKINGS INC-CL A","DKNG","26142V105",604328,17398603.12,2.41],[19,"ROBLOX CORP -CLASS A","RBLX","771049103",414007,17181290.5,2.38],[20,"CROWDSTRIKE HOLDINGS INC - A","CRWD","22788C105",23065,14940123.1,2.07],[21,"ADYEN NV","ADYEN","BZ1HM42",15454,14324254.88,1.98],[22,"SEA LTD-ADR","SE","81141R100",164875,13592295.0,1.88],[23,"SPOTIFY TECHNOLOGY SA","SPOT","L8681T102",26964,13565588.4,1.88],[24,"NU HOLDINGS LTD/CAYMAN ISL-A","NU","G6683N103",1115304,12959832.48,1.79],[25,"BITMINE IMMERSION TECHNOLOGI","BMNR","09175A206",794786,12430453.04,1.72],[26,"KLARNA GROUP PLC","KLAR","G5279N105",741301,11697729.78,1.62],[27,"AIRBNB INC-CLASS A","ABNB","009066101",89057,11497258.7,1.59],[28,"ETORO GROUP LTD-A","ETOR","G32089107",268209,10127571.84,1.4],[29,"FUTU HOLDINGS LTD-ADR","FUTU","36118L106",104768,9736090.24,1.35],[30,"DOORDASH INC - A","DASH","25809K105",61102,9226402.0,1.28],[31,"ALIBABA GROUP HOLDING-SP ADR","BABA","01609W102",70822,8098495.7,1.12],[32,"ZILLOW GROUP INC - C","Z","98954M200",158800,5388084.0,0.75],[33,"3IQ ETHER STAKING ETF","ETHQ/U","BQ84B35",538277,3455738.34,0.48],[34,"JSC KASPI.KZ ADR","KSPI","BJY21K1",43220,3396011.5,0.47],[35,"PAYPAY CORP","PAYP","70450C101",254990,3429615.5,0.47],[36,"3IQ SOLANA STAKING ETF","SOLQ/U","BTRDQ40",382283,2006985.75,0.28],[37,"CANTON STRATEGIC HOLDINGS IN","CNTN","432705309",422075,1245121.25,0.17],[38,"GOLDMAN FS TRSY OBLIG INST 468","","X9USDGSFT",569193,569192.74,0.08],[39,"BRERA HOLDINGS PLC-CL","B","G13311132",91322,459349.66,0.06],[40,"BRERA HOLDINGS PLC WTS","BREADUMMY","",78805,211198.2,0.03]]},"ARKQ":{"fullName":"ARK Autonomous Tech. & Robotics ETF","asOf":"06/11/2026","holdings":[[1,"TESLA INC","TSLA","88160R101",558808,213235544.72,10.25],[2,"ADVANCED MICRO DEVICES","AMD","007903107",375390,169826436.0,8.16],[3,"TERADYNE INC","TER","880770102",428051,148786247.09,7.15],[4,"ROCKET LAB","RKLB","773121108",1112765,116895963.25,5.62],[5,"KRATOS DEFENSE & SECURITY","KTOS","50077B207",2092404,114705587.28,5.51],[6,"ALPHABET INC-CL C","GOOG","02079K107",278987,98571686.84,4.74],[7,"DEERE & CO","DE","244199105",150529,84303766.45,4.05],[8,"PALANTIR TECHNOLOGIES INC-A","PLTR","69608A108",593134,77231978.14,3.71],[9,"TAIWAN SEMICONDUCTOR-SP ADR","TSM","874039100",165330,67420733.3,3.24],[10,"AMAZON.COM INC","AMZN","023135106",269850,64224300.0,3.09],[11,"L3HARRIS TECHNOLOGIES INC","LHX","502431109",210765,63861795.0,3.07],[12,"NVIDIA CORP","NVDA","67066G104",299187,59963058.54,2.88],[13,"AEROVIRONMENT INC","AVAV","008073108",326113,56394721.09,2.71],[14,"CATERPILLAR INC","CAT","149123101",56342,48237766.72,2.32],[15,"INTUITIVE MACHINES INC","LUNR","46125A100",1794209,47609335.82,2.29],[16,"ARCHER AVIATION INC-A","ACHR","03945R102",9198517,46452510.85,2.23],[17,"TRIMBLE INC","TRMB","896239100",766605,38790213.0,1.86],[18,"KOMATSU LTD -SPONS ADR","KMTUY","500458401",933631,37662674.54,1.81],[19,"ELBIT SYSTEMS LTD","ESLT","M3760D101",41267,33796434.99,1.62],[20,"IRIDIUM COMMUNICATIONS INC","IRDM","46269C102",735271,33535710.31,1.61],[21,"AURORA INNOVATION INC","AUR","051774107",5446359,32950471.95,1.58],[22,"BWX TECHNOLOGIES INC","BWXT","05605H100",179007,32758281.0,1.57],[23,"BAIDU INC - SPON ADR","BIDU","056752108",275888,32411322.24,1.56],[24,"CAMECO CORP","CCJ","13321L108",341489,32451699.67,1.56],[25,"BROADCOM INC","AVGO","11135F101",85502,31815294.2,1.53],[26,"JOBY AVIATION INC","JOBY","G65163100",3485126,30878216.36,1.48],[27,"SYMBOTIC INC","SYM","87151X101",690304,28468136.96,1.37],[28,"INTUITIVE SURGICAL INC","ISRG","46120E602",62627,25803576.54,1.24],[29,"DOORDASH INC - A","DASH","25809K105",149618,22592318.0,1.09],[30,"TELEDYNE TECHNOLOGIES INC","TDY","879360105",35659,21443539.65,1.03],[31,"SYNOPSYS INC","SNPS","871607107",45973,21172405.42,1.02],[32,"WERIDE INC-ADR","WRD","950915108",3495319,21321445.9,1.02],[33,"OKLO INC","OKLO","02156V109",374485,20229679.7,0.97],[34,"KODIAK AI INC","KDK","500081104",3466036,20068348.44,0.96],[35,"STRATA CRITICAL MEDICAL INC","SRTA","092667104",3539227,19394963.96,0.93],[36,"BYD CO LTD-UNSPONSORED ADR","BYDDY","05606L100",1731642,19048062.0,0.92],[37,"X-ENERGY INC","XE","98386P102",975776,17583483.52,0.85],[38,"PONY AI INC","PONY","732908108",2073518,16961377.24,0.82],[39,"GOLDMAN FS TRSY OBLIG INST 468","","X9USDGSFT",6014616,6014615.56,0.29],[40,"ALPHABET INC-CL A","GOOGL","02079K305",16456,5864589.28,0.28]]},"ARKVX":{"fullName":"ARK Venture Fund","asOf":"05/31/2026","holdings":[[1,"SPACEX","","",null,null,11.38],[2,"OPENAI","","",null,null,8.48],[3,"ANTHROPIC, INC.","","",null,null,6.4],[4,"TENSTORRENT HOLDINGS INC.","","",null,null,4.52],[5,"KALSHI INC.","","",null,null,3.96],[6,"REPLIT, INC.","","",null,null,3.49],[7,"AYAR LABS","","",null,null,3.17],[8,"FIGURE AI INC.","","",null,null,2.99],[9,"ABSCI","ABSI","00091E109",null,null,2.38],[10,"CELLARES INC.","","",null,null,2.34],[11,"DATABRICKS, INC.","","",null,null,2.33],[12,"ZIPLINE INTERNATIONAL INC.","","",null,null,2.15],[13,"RADIANT INDUSTRIES, INC","","",null,null,1.99],[14,"BOOM TECHNOLOGY, INC.","","",null,null,1.96],[15,"NEURALINK CORP.","","",null,null,1.93],[16,"BEAM THERAPEUTICS","BEAM","07373V105",null,null,1.83],[17,"HYDRA HOST, INC.","","",null,null,1.75],[18,"CRISPR THERAPEUTICS AG","CRSP","H17182108",null,null,1.63],[19,"X-ENERGY REACTOR COMPANY, LLC","","",null,null,1.62],[20,"MANNA DRONE DELIVERY INC.","","",null,null,1.61],[21,"10X GENOMICS, INC.","TXG","88025U109",null,null,1.45],[22,"EPIC GAMES, INC","","",null,null,1.43],[23,"IAMBIC THERAPEUTICS, INC.","","",null,null,1.42],[24,"TEMPUS AI","TEM","88023B103",null,null,1.42],[25,"LAMBDA","","",null,null,1.41],[26,"ALAMAR BIOSCIENCES, INC.","ALMR","010911105",null,null,1.27],[27,"SHIELD AI","","",null,null,1.21],[28,"CANTON STRATEGIC HOLDINGS","THAR","432705309",null,null,1.18],[29,"SECURITIZE, INC.","","",null,null,1.17],[30,"LUCRA INC.","","",null,null,1.16],[31,"APPTRONIK, INC.","","",null,null,1.15],[32,"CRUSOE INC","","",null,null,1.15],[33,"IMPULSE LABS INC.","","",null,null,1.14],[34,"ARCHITECT FINANCIAL TECHNOLOGIES INC.","","",null,null,1.05],[35,"PRIME MEDICINE","PRME","74168J101",null,null,1.03],[36,"INTELLIA THERAPEUTICS","NTLA","45826J105",null,null,0.94],[37,"KODIAK ROBOTICS, INC.","KDK","500081104",null,null,0.81],[38,"GATIK AI INC.","","",null,null,0.71],[39,"TESLA, INC.","TSLA","88160R101",null,null,0.67],[40,"DISCORD INC.","","",null,null,0.64],[41,"HAMMERSPACE, INC.","","",null,null,0.64],[42,"BLOCKDAEMON, INC.","","",null,null,0.63],[43,"PORTAL SPACE SYSTEMS","","",null,null,0.61],[44,"HARK LABS, INC.","","",null,null,0.58],[45,"ROBINHOOD MARKETS, INC.","HOOD","770700102",null,null,0.57],[46,"TWIST BIOSCIENCES","TWST","90184D100",null,null,0.54],[47,"RECURSION PHARMACEUTICALS, INC.","RXRX","75629V104",null,null,0.46],[48,"MYTHICAL, INC.","","",null,null,0.44],[49,"PERPLEXITY AI, INC.","","",null,null,0.41],[50,"REVOLUT GROUP HOLDINGS LTD","","",null,null,0.38],[51,"GENEDX HOLDINGS CORP","WGS","81663L200",null,null,0.37],[52,"GENERATE:BIOMEDICINES, INC.","GENB","370920100",null,null,0.37],[53,"LILA SCIENCES, INC.","","",null,null,0.37],[54,"RELATION THERAPEUTICS INC.","","",null,null,0.37],[55,"UMOJA BIOPHARMA","","",null,null,0.35],[56,"COINBASE GLOBAL, INC.","COIN","19260Q107",null,null,0.3],[57,"ARCHER AVIATION INC.","ACHR","03945R102",null,null,0.29],[58,"SHOPIFY INC.","SHOP","82509L107",null,null,0.27],[59,"PACIFIC BIOSCIENCES OF CALIFORNIA, INC.","PACB","69404D108",null,null,0.24],[60,"BITMINE IMMERSION TECHNOLOGIES, INC.","BMNR","09175A206",null,null,0.22],[61,"ROBLOX CORPORATION","RBLX","771049103",null,null,0.2],[62,"FREENOME, INC","","",null,null,0.14],[63,"CHIPPER CASH","","",null,null,0.13],[64,"GAMEFAM, INC.","","",null,null,0.12],[65,"GROQ, INC.","","",null,null,0.12],[66,"ATOMIC VAULTS, INC.","","",null,null,0.09],[67,"FIRMLY, INC.","","",null,null,0.09],[68,"KINO TECH, INC.","","",null,null,0.08],[69,"PAVE FINANCIAL INC.","","",null,null,0.08],[70,"AXIOM SPACE, INC.","","",null,null,0.07],[71,"FLEXPORT, INC","","",null,null,0.0],[72,"OUTRIDER TECHNOLOGIES, INC.","","",null,null,0.0],[73,"SORTIUM INC.","","",null,null,0.0],[74,"TILDA TECHNOLOGIES INC. (DBA HUMATA)","","",null,null,0.0]]}};

function buildArkTabs() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const prev = readSnapshot_(ss);
  ARK_FUND_ORDER.forEach(code => buildFundSheet_(ss, code, prev));
  buildSummarySheet_(ss, prev);
  buildChangesSheet_(ss, prev);
  writeSnapshot_(ss);
  ss.toast(prev ? "갱신 완료: ARK_변동 탭에서 직전 대비 변화를 확인하세요"
                : "최초 실행 완료: 스냅샷 저장됨. 다음 갱신부터 변동이 표시됩니다", "ARK 포트폴리오 빌더 v2", 8);
}

function key_(h) { return h[2] || h[1]; }

function getOrReset_(ss, name) {
  let sh = ss.getSheetByName(name);
  if (sh) { sh.clear(); sh.getDataRange().clearFormat(); }
  else sh = ss.insertSheet(name);
  return sh;
}

// ---------- 스냅샷 ----------
function readSnapshot_(ss) {
  const sh = ss.getSheetByName(ARK_SNAP_SHEET);
  if (!sh || sh.getLastRow() < 2) return null;
  const vals = sh.getRange(2, 1, sh.getLastRow() - 1, 5).getValues();
  const data = {}, asOf = {};
  vals.forEach(r => {
    const fund = r[0];
    if (!data[fund]) data[fund] = {};
    data[fund][r[1]] = { name: r[2], w: Number(r[3]) };
    asOf[fund] = r[4];
  });
  return { data: data, asOf: asOf };
}

function writeSnapshot_(ss) {
  let sh = ss.getSheetByName(ARK_SNAP_SHEET);
  if (sh) sh.clear(); else sh = ss.insertSheet(ARK_SNAP_SHEET);
  const rows = [["fund","key","name","weight","asOf"]];
  ARK_FUND_ORDER.forEach(code =>
    ARK_DATA[code].holdings.forEach(h =>
      rows.push([code, key_(h), h[1], h[6], ARK_DATA[code].asOf])));
  sh.getRange(1, 1, rows.length, 5).setValues(rows);
  sh.hideSheet();
}

// ---------- 펀드별 탭 ----------
function buildFundSheet_(ss, code, prev) {
  const fd = ARK_DATA[code];
  const sh = getOrReset_(ss, "ARK_" + code);
  const isVx = code === "ARKVX";
  const old = prev && prev.data[code] ? prev.data[code] : null;
  const prevAsOf = prev && prev.asOf[code] ? prev.asOf[code] : null;

  sh.getRange(1, 1).setValue(code + " — " + fd.fullName + "  (기준일: " + fd.asOf +
      (prevAsOf ? " | 비교: " + prevAsOf : "") + ", 출처: ark-funds.com)")
    .setFontWeight("bold").setFontSize(11);

  const header = isVx
    ? ["순위","종목명","Ticker","CUSIP","비중(%)","Δ(%p)","구분"]
    : ["순위","종목명","Ticker","CUSIP","보유주수","평가액($)","비중(%)","Δ(%p)"];
  sh.getRange(3, 1, 1, header.length).setValues([header])
    .setFontWeight("bold").setBackground("#1a73e8").setFontColor("#ffffff");

  const rows = fd.holdings.map(h => {
    let delta = "";
    if (old) {
      const k = key_(h);
      delta = (k in old) ? Math.round((h[6] - old[k].w) * 100) / 100 : "신규";
    }
    return isVx
      ? [h[0], h[1], h[2], h[3], h[6], delta, h[2] ? "상장" : "비상장/기타"]
      : [h[0], h[1], h[2], h[3], h[4], h[5], h[6], delta];
  });
  sh.getRange(4, 1, rows.length, header.length).setValues(rows);

  const wCol = isVx ? 5 : 7;
  if (!isVx) {
    sh.getRange(4, 5, rows.length, 1).setNumberFormat("#,##0");
    sh.getRange(4, 6, rows.length, 1).setNumberFormat("$#,##0.00");
  }
  sh.getRange(4, wCol, rows.length, 1).setNumberFormat('0.00"%"');
  sh.getRange(4, wCol + 1, rows.length, 1).setNumberFormat('+0.00;-0.00;0.00');
  sh.setFrozenRows(3);
  sh.autoResizeColumns(1, header.length);

  const totW = fd.holdings.reduce((s, h) => s + h[6], 0);
  const last = 4 + rows.length;
  sh.getRange(last, 2).setValue("합계 (" + rows.length + "종목)").setFontWeight("bold");
  sh.getRange(last, wCol).setValue(totW).setNumberFormat('0.00"%"').setFontWeight("bold");
}

// ---------- 요약 탭 ----------
function buildSummarySheet_(ss, prev) {
  const sh = getOrReset_(ss, "ARK_요약");
  sh.getRange(1, 1).setValue("ARK 6개 펀드 교차분석 — 2개 이상 펀드에 중복 편입된 종목")
    .setFontWeight("bold").setFontSize(12);
  sh.getRange(2, 1).setValue("기준일: ETF 5종 06/11/2026 · ARKVX 05/31/2026 | 출처: ark-funds.com | Δ는 직전 스냅샷 대비 비중 합계 증감(%p)");

  const map = {};
  ARK_FUND_ORDER.forEach(code => {
    ARK_DATA[code].holdings.forEach(h => {
      const key = key_(h);
      if (!map[key]) map[key] = { name: h[1], ticker: h[2], w: {}, cnt: 0, sum: 0 };
      map[key].w[code] = h[6];
      map[key].cnt++;
      map[key].sum += h[6];
    });
  });

  // 직전 스냅샷의 종목별 비중 합계
  const prevSum = {};
  if (prev) {
    ARK_FUND_ORDER.forEach(code => {
      const old = prev.data[code] || {};
      Object.keys(old).forEach(k => { prevSum[k] = (prevSum[k] || 0) + old[k].w; });
    });
  }

  const items = Object.values(map).filter(x => x.cnt >= 2)
    .sort((a, b) => b.cnt - a.cnt || b.sum - a.sum);

  const header = ["Ticker","종목명","편입 펀드 수"].concat(ARK_FUND_ORDER)
    .concat(["비중 합계","Δ합계(%p)","최대 비중 펀드"]);
  sh.getRange(4, 1, 1, header.length).setValues([header])
    .setFontWeight("bold").setBackground("#0b5394").setFontColor("#ffffff");

  const rows = items.map(x => {
    let maxF = "", maxW = -1;
    ARK_FUND_ORDER.forEach(c => { if ((x.w[c] || 0) > maxW) { maxW = x.w[c] || 0; maxF = c; } });
    const k = x.ticker || x.name;
    let dlt = "";
    if (prev) dlt = (k in prevSum) ? Math.round((x.sum - prevSum[k]) * 100) / 100 : "신규";
    return [x.ticker, x.name, x.cnt]
      .concat(ARK_FUND_ORDER.map(c => x.w[c] !== undefined ? x.w[c] : ""))
      .concat([x.sum, dlt, maxF + " (" + maxW.toFixed(2) + "%)"]);
  });
  sh.getRange(5, 1, rows.length, header.length).setValues(rows);
  sh.getRange(5, 4, rows.length, 7).setNumberFormat('0.00"%"');
  sh.getRange(5, 11, rows.length, 1).setNumberFormat('+0.00;-0.00;0.00');
  sh.setFrozenRows(4);
  sh.autoResizeColumns(1, header.length);

  const rules = sh.getConditionalFormatRules();
  rules.push(SpreadsheetApp.newConditionalFormatRule()
    .setGradientMaxpoint("#34a853").setGradientMinpoint("#ffffff")
    .setRanges([sh.getRange(5, 3, rows.length, 1)]).build());
  sh.setConditionalFormatRules(rules);
}

// ---------- 변동 탭 ----------
function buildChangesSheet_(ss, prev) {
  const sh = getOrReset_(ss, "ARK_변동");
  sh.getRange(1, 1).setValue("ARK 변동 리포트 — 직전 스냅샷 대비 (신규 편입 / 제외 / ±0.05%p 이상 비중 변화)")
    .setFontWeight("bold").setFontSize(12);

  if (!prev) {
    sh.getRange(3, 1).setValue("첫 실행: 비교 기준 스냅샷이 없습니다. 이번 실행으로 스냅샷이 저장되었으니, 다음 갱신 실행부터 변동이 여기에 표시됩니다.");
    return;
  }

  const catOrder = { "신규 편입": 0, "제외": 1, "비중 증가": 2, "비중 감소": 3 };
  const rows = [];
  ARK_FUND_ORDER.forEach(code => {
    const old = prev.data[code];
    if (!old) return;
    const cur = {};
    ARK_DATA[code].holdings.forEach(h => {
      const k = key_(h);
      cur[k] = true;
      if (!(k in old)) {
        rows.push([code, "신규 편입", h[2], h[1], "", h[6], ""]);
      } else {
        const dlt = Math.round((h[6] - old[k].w) * 100) / 100;
        if (Math.abs(dlt) >= 0.05)
          rows.push([code, dlt > 0 ? "비중 증가" : "비중 감소", h[2], h[1], old[k].w, h[6], dlt]);
      }
    });
    Object.keys(old).forEach(k => {
      if (!cur[k]) rows.push([code, "제외", "", old[k].name, old[k].w, "", ""]);
    });
  });

  rows.sort((a, b) =>
    ARK_FUND_ORDER.indexOf(a[0]) - ARK_FUND_ORDER.indexOf(b[0]) ||
    catOrder[a[1]] - catOrder[b[1]] ||
    Math.abs(b[6] || b[4] || 0) - Math.abs(a[6] || a[4] || 0));

  sh.getRange(2, 1).setValue("비교 기준: " + ARK_FUND_ORDER.map(c => c + " " + (prev.asOf[c] || "-")).join(" · ") +
    " → 현재: " + ARK_FUND_ORDER.map(c => ARK_DATA[c].asOf).join(" · "));

  const header = ["펀드","구분","Ticker","종목명","이전 비중(%)","현재 비중(%)","Δ(%p)"];
  sh.getRange(4, 1, 1, header.length).setValues([header])
    .setFontWeight("bold").setBackground("#b45309").setFontColor("#ffffff");

  if (rows.length === 0) {
    sh.getRange(5, 1).setValue("직전 스냅샷과 동일 — 변동 없음");
  } else {
    sh.getRange(5, 1, rows.length, header.length).setValues(rows);
    sh.getRange(5, 5, rows.length, 2).setNumberFormat('0.00"%"');
    sh.getRange(5, 7, rows.length, 1).setNumberFormat('+0.00;-0.00;0.00');
    // 구분 색상
    const colors = { "신규 편입": "#d9ead3", "제외": "#f4cccc", "비중 증가": "#d0e0e3", "비중 감소": "#fff2cc" };
    rows.forEach((r, i) => sh.getRange(5 + i, 2).setBackground(colors[r[1]] || null));
  }
  sh.setFrozenRows(4);
  sh.autoResizeColumns(1, header.length);
}
