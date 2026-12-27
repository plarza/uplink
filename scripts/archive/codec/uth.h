// UTH1 collision hulls. A record is u32 n then n planes (nx,ny,nz,d). Curved facets are stored as their triangle.
typedef struct{P2 fol[4],mt[2][8],mfar[2][24],mfarb[24][24],mneg[4],kind[4],count[8][64],ty[8][8][16],dgrid[4],hit[4],far[24],farb[24][24],raw[8][32];Num d[8][3],nn,ds;}HM;
#define NQ 1048576.
static int tree(Rc*r,P2*p,int bits,int v){int n=1;for(int b=bits-1;b>=0;b--)n=n*2+x(r,&p[n],v>>b&1);return n-(1<<bits);}
static float word(Rc*r,P2*p,float f){u32 v;memcpy(&v,&f,4);u32 o=0;for(int b=31;b>=0;b--){int bit;if(b>=20)bit=x(r,&p[b],v>>b&1);else{static P2 half;half.a=half.b=16384;bit=x(r,&half,v>>b&1);}o|=(u32)bit<<b;}memcpy(&f,&o,4);return f;}
static void prism(const float*t,float*o){double p[3][3],e[3][3];for(int i=0;i<9;i++)p[i/3][i%3]=t[i/3*8+i%3];for(int i=0;i<3;i++)for(int j=0;j<3;j++)e[i][j]=p[(i+1)%3][j]-p[i][j];
 double n[3]={e[0][1]*e[1][2]-e[0][2]*e[1][1],e[0][2]*e[1][0]-e[0][0]*e[1][2],e[0][0]*e[1][1]-e[0][1]*e[1][0]};double l=sqrt(n[0]*n[0]+n[1]*n[1]+n[2]*n[2]);if(l<1e-12)l=1e-12;for(int j=0;j<3;j++)n[j]/=l;
 double d=n[0]*p[0][0]+n[1]*p[0][1]+n[2]*p[0][2];for(int j=0;j<3;j++){o[j]=n[j];o[4+j]=-n[j];}o[3]=d+.125;o[7]=-d+.125;
 for(int i=0;i<3;i++){double s[3]={e[i][1]*n[2]-e[i][2]*n[1],e[i][2]*n[0]-e[i][0]*n[2],e[i][0]*n[1]-e[i][1]*n[0]};double q=sqrt(s[0]*s[0]+s[1]*s[1]+s[2]*s[2]);if(q<1e-12)q=1e-12;double c=0;for(int j=0;j<3;j++){s[j]/=q;c+=s[j]*p[i][j];o[8+i*4+j]=s[j];}o[11+i*4]=c;}}
// corners of a prism: where consecutive side planes meet on the facet
static int corners(const float*q,float*t){double n[3]={q[0],q[1],q[2]},d=(double)q[3]-.125;for(int i=0;i<3;i++)if(q[i]!=-q[4+i])return 0;if(fabs(q[3]+q[7]-.25)>.01)return 0;
 for(int i=0;i<3;i++){const float*a=q+8+((i+2)%3)*4,*b=q+8+i*4;double c1[3]={(double)a[1]*b[2]-(double)a[2]*b[1],(double)a[2]*b[0]-(double)a[0]*b[2],(double)a[0]*b[1]-(double)a[1]*b[0]};double D=n[0]*c1[0]+n[1]*c1[1]+n[2]*c1[2];if(fabs(D)<1e-6)return 0;
  double c2[3]={b[1]*n[2]-b[2]*n[1],b[2]*n[0]-b[0]*n[2],b[0]*n[1]-b[1]*n[0]},c3[3]={n[1]*a[2]-n[2]*a[1],n[2]*a[0]-n[0]*a[2],n[0]*a[1]-n[1]*a[0]};
  for(int j=0;j<3;j++)t[i*8+j]=(d*c1[j]+a[3]*c2[j]+b[3]*c3[j])/D;for(int j=3;j<8;j++)t[i*8+j]=0;}
 return 1;}
// worst distance from the original facet's corners to the rebuilt planes
static double off(const float*t,const float*o){double w=0;for(int i=0;i<3;i++){const float*p=t+i*8;double z=o[0]*(double)p[0]+o[1]*(double)p[1]+o[2]*(double)p[2]-(o[3]-.125);w=fmax(w,fabs(z));const float*a=o+8+((i+2)%3)*4,*b=o+8+i*4;w=fmax(w,fabs(a[0]*(double)p[0]+a[1]*(double)p[1]+a[2]*(double)p[2]-a[3]));w=fmax(w,fabs(b[0]*(double)p[0]+b[1]*(double)p[1]+b[2]*(double)p[2]-b[3]));}return w;}
static const float AX[6][3]={{-1,0,0},{1,0,0},{0,-1,0},{0,1,0},{0,0,-1},{0,0,1}};
static void hulls(Rc*r,u32*w,size_t nw,float*tri,int*nt){ // w in or out
 HM*M=malloc(sizeof*M);for(P2*p=(P2*)M;p<(P2*)(M+1);p++)p->a=p->b=16384,p->n=0;
 float*pl=malloc(nw*4+64);int np=0;int*hash=malloc(4<<18),*nx=malloc(nw+64);if(!r->dec)memset(hash,-1,4<<18);
 u32*his=malloc((nw/4+8)*4);int nh=0,ptr=-1,fp=0,pn=0;int*h2=malloc(4<<18),*n2=malloc(nw+64);if(!r->dec)memset(h2,-1,4<<18);
 float side[6]={0};
 size_t at=0;int pk=0,last=6;int used=0;
 while(at<nw){float q[20];int n=r->dec?0:(int)w[at],isp=0;const float*src=(float*)(w+at+1);
  if(!r->dec&&n==5&&corners(src,tri+used*24)){float g[24];for(int i=0;i<24;i++)g[i]=0;for(int i=0;i<3;i++)for(int j=0;j<3;j++)g[i*8+j]=grid(tri[used*24+i*8+j])/64.;prism(g,q);isp=off(tri+used*24,q)<.04;for(int i=0;i<20&&isp;i++)if(i%4<3&&fabs(q[i]-src[i])>.01)isp=0;}
  isp=x(r,&M->kind[pk],isp);pk=isp;
  if(isp){if(r->dec){w[at]=5;prism(tri+used*24,(float*)(w+at+1));}used++;at+=21;continue;}
  n=tree(r,M->count[MIN(last,7)],6,MIN(n,63));if(n==63)n+=(int)word(r,M->raw[7],(float)((r->dec?0:(int)w[at])-63));if(r->dec)w[at]=n;last=n>7?7:n;
  int pt=7;float pd=0;for(int i=0;i<n&&at+1+i*4+4<=nw;i++){float*o=(float*)(w+at+1+i*4);int big=n>6;
   {/* a whole plane again, or its opposite: the one after the last repeat, or a distance back */
    int hit=0,m=-1,ng=0;u32 HH[2]={0,0};if(!r->dec)for(int s=0;s<2;s++){u32 k[4];for(int j=0;j<4;j++){float f=s?-o[j]+0.f:o[j]+0.f;memcpy(&k[j],&f,4);}for(int j=0;j<4;j++)HH[s]=(HH[s]^k[j])*0x9e3779b1u,HH[s]^=HH[s]>>14;HH[s]&=(1<<18)-1;}
    #define SAME(h,s) ({const float*z=(float*)(w+his[h]);int e=1;for(int j=0;j<4;j++)if((s?-z[j]:z[j])!=(r->dec?0:ORG(o,j)))e=0;e;})
    #define ORG(o,j) o[j]
    if(ptr>=0&&ptr+1<nh){hit=!r->dec&&SAME(ptr+1,0);if(x(r,&M->fol[fp],!hit)==0){hit=1;m=ptr+1;}else hit=0;fp=(fp<<1|hit)&3;}
    if(!hit&&nh){if(!r->dec){for(int s=0;s<2&&m<0;s++){int t=0;for(int c=h2[HH[s]];c>=0&&t<64;c=n2[c],t++)if(SAME(c,s)){m=c;ng=s;break;}}int d=nh-1-m;if(m>=0&&d>=(o[0]!=0&&o[1]!=0||o[0]!=0&&o[2]!=0||o[1]!=0&&o[2]!=0?1<<20:64))m=-1;}
     if(x(r,&M->mt[big][MIN(i,7)],m<0)==0){ng=x(r,&M->mneg[fp],ng);int d=nh-1-m,L=d?32-__builtin_clz(d):0,k=0;while(k<23&&x(r,&M->mfar[ng][k],L>k))k++;if(r->dec)d=k?1<<(k-1):0;for(int b=k-2;b>=0;b--){int v=x(r,&M->mfarb[k][b],d>>b&1);if(r->dec)d|=v<<b;}m=nh-1-d;if(m<0||m>=nh)m=0;hit=1;}else m=-1;}
    if(!r->dec){n2[nh]=h2[HH[0]];h2[HH[0]]=nh;}his[nh++]=(u32)(at+1+i*4);
    if(hit){if(r->dec){const float*z=(float*)(w+his[m]);for(int j=0;j<4;j++)o[j]=ng?-z[j]:z[j];}ptr=m;pt=6;for(int j=0;j<6;j++)if(o[0]==AX[j][0]&&o[1]==AX[j][1]&&o[2]==AX[j][2])pt=j;pd=o[3];if(pt<6&&fabs(o[3])<1e6)side[pt]=(float)(floor(o[3]*64.+.5)/64.);continue;}
   }
   int ty=6;if(!r->dec)for(int j=0;j<6;j++)if(!memcmp(o,AX[j],12)||(o[0]==AX[j][0]&&o[1]==AX[j][1]&&o[2]==AX[j][2])){ty=j;break;}
   ty=tree(r,M->ty[MIN(i,7)][pt],3,ty);
   if(ty<6){float d=o[3];if(r->dec)memcpy(o,AX[ty],12);double z=(double)d*64;int ok=!r->dec&&z==rint(z)&&fabs(z)<1e8;int pair=(ty&1)&&pt==ty-1;
    if(x(r,&M->dgrid[0],!ok)==0){i32 b=pair?(i32)(-pd*64):0;i32 prev=0;if(!pair){/* same side of the hull before */ prev=(i32)lrint(M->kind[0].a*0);}
     if(!pair)b=(i32)floor(side[ty]*64.+.5);(void)prev;i32 v=num(r,&M->d[ty][pair],big,r->dec?0:(i32)z-b);d=(b+v)/64.f;side[ty]=d;}
    else d=word(r,M->raw[3],d);
    o[3]=d;pd=d;}
   else{ // sloped: a normal seen before (or its opposite), else two components and the rest from unit length
    u32 H=0;int id=-1,neg=0;float key[3]={o[0]+0.f,o[1]+0.f,o[2]+0.f};if(!r->dec){for(neg=0;neg<2&&id<0;neg++){u32 k[3];for(int j=0;j<3;j++)k[j]=(u32)(i32)lrint((neg?-1:1)*(double)key[j]*NQ);H=0;for(int j=0;j<3;j++)H=(H^k[j])*0x9e3779b1u,H^=H>>14;H&=(1<<18)-1;
      for(id=hash[H];id>=0;id=nx[id])if(((i32*)pl)[id*4]==(i32)k[0]&&((i32*)pl)[id*4+1]==(i32)k[1]&&((i32*)pl)[id*4+2]==(i32)k[2])break;if(id>=0)break;}}
    i32 c[3];
    if(x(r,&M->hit[big],id<0)==0){int d=np-1-id,L=d?32-__builtin_clz(d):0,k=0;while(k<23&&x(r,&M->far[k],L>k))k++;if(r->dec)d=k?1<<(k-1):0;for(int b=k-2;b>=0;b--){int v=x(r,&M->farb[k][b],d>>b&1);if(r->dec)d|=v<<b;}id=np-1-d;if(id<0||id>=np)id=0;
     neg=x(r,&M->dgrid[2+(d==0)],neg);for(int j=0;j<3;j++)c[j]=((i32*)pl)[id*4+j]*(neg?-1:1);}
    else{int big1=0;for(int j=0;j<3;j++)c[j]=(i32)lrint((double)key[j]*NQ);if(fabs(key[1])>fabs(key[big1]))big1=1;if(fabs(key[2])>fabs(key[big1]))big1=2;big1=tree(r,M->raw[0],2,big1);if(big1>2)big1=2;
     int sg=x(r,&M->raw[1][big1],c[big1]<0);double rest=1;for(int j=0;j<3;j++)if(j!=big1){int zc=j;c[j]=num(r,&M->nn,zc,c[j]);rest-=(double)c[j]*c[j]/(NQ*NQ);}
     if(r->dec||1)c[big1]=(i32)floor(sqrt(rest>0?rest:0)*NQ+.5)*(sg?-1:1);
     ((i32*)pl)[np*4]=c[0];((i32*)pl)[np*4+1]=c[1];((i32*)pl)[np*4+2]=c[2];if(!r->dec){u32 k[3];for(int j=0;j<3;j++)k[j]=(u32)(i32)lrint((double)key[j]*NQ);H=0;for(int j=0;j<3;j++)H=(H^k[j])*0x9e3779b1u,H^=H>>14;H&=(1<<18)-1;((i32*)pl)[np*4+big1]=(i32)k[big1];nx[np]=hash[H];hash[H]=np;}np++;}
    static __thread i32 ld;if(at==0)ld=0;i32 z=r->dec?0:(i32)lrint((double)o[3]*64);i32 v=num(r,&M->ds,big,z-(neg==1&&0?0:0)-0);(void)ld;
    if(r->dec){double l=sqrt((double)c[0]*c[0]+(double)c[1]*c[1]+(double)c[2]*c[2]);if(l<1)l=1;for(int j=0;j<3;j++)o[j]=c[j]/l;o[3]=v/64.f;}
    pd=0;}
   pt=ty;}
  at+=1+n*4;}
 *nt=used;free(M);free(his);free(h2);free(n2);free(pl);free(hash);free(nx);}
